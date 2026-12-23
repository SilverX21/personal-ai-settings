## Error Handling

Preserve the existing error contract, including response DTOs, domain exceptions
and their HTTP mappings. If project rules and implementation disagree, explain
the conflict and ask before migrating. Never remove an existing type or add a
package just to match an example.

For new solutions, choose one result pattern. Default to `ErrorOr<T>` when
approved. Choose a minimal custom `Result<T>` if preferred or if dependencies
are restricted. In either pattern, return expected failures as values and
map them to HTTP at the API boundary.

### ErrorOr example

```csharp
// ✅ Domain errors as static definitions
public static class PlayerErrors
{
    public static readonly Error NotFound =
        Error.NotFound("Player.NotFound", "Player was not found.");
}

// ✅ Use cases return ErrorOr<T>
public async Task<ErrorOr<PlayerDto>> GetAsync(Guid id, CancellationToken cancellationToken)
{
    var player = await repository.GetAsync(id, cancellationToken);
    return player is null ? PlayerErrors.NotFound : player.ToDto();
}

// ✅ Endpoints map ErrorOr → ProblemDetails via the shared ToProblem() extension
return result.Match(Results.Ok, errors => errors.ToProblem());
```

The shared extension — one per solution, next to the endpoints. The error *type* carries the
status, so services never attach status codes themselves:

```csharp
public static class ErrorOrHttpExtensions
{
    public static ProblemHttpResult ToProblem(this IReadOnlyList<Error> errors)
    {
        var first = errors[0];
        var status = first.Type switch
        {
            ErrorType.Validation   => StatusCodes.Status422UnprocessableEntity, // domain rule; request shape → 400 ValidationProblem
            ErrorType.NotFound     => StatusCodes.Status404NotFound,
            ErrorType.Conflict     => StatusCodes.Status409Conflict,
            ErrorType.Unauthorized => StatusCodes.Status401Unauthorized,
            ErrorType.Forbidden    => StatusCodes.Status403Forbidden,
            _                      => StatusCodes.Status500InternalServerError,
        };
        return TypedResults.Problem(statusCode: status, title: first.Description,
            extensions: new Dictionary<string, object?> { ["errorCode"] = first.Code });
    }
}
```

### Dependency-free Result<T>

This .NET 8 example uses factory methods so a default-initialized value cannot
masquerade as success. Use a stable domain code and a client-safe description.

```csharp
public sealed record Error(string Code, string Description);

public sealed class Result<T> where T : notnull
{
    private readonly T? _value;
    private readonly Error? _error;

    private Result(T? value, Error? error) => (_value, _error) = (value, error);

    public static Result<T> Ok(T value)
    {
        ArgumentNullException.ThrowIfNull(value);
        return new(value, null);
    }

    public static Result<T> Fail(Error error)
    {
        ArgumentNullException.ThrowIfNull(error);
        ArgumentException.ThrowIfNullOrWhiteSpace(error.Code);
        ArgumentException.ThrowIfNullOrWhiteSpace(error.Description);
        return new(default, error);
    }

    public TOut Match<TOut>(Func<T, TOut> onSuccess, Func<Error, TOut> onError) =>
        _error is null ? onSuccess(_value!) : onError(_error);
}
```

Return `Result<PlayerDto>.Ok(player.ToDto())` or
`Result<PlayerDto>.Fail(new Error("Player.NotFound", "Player was not found."))`.
Keep the mapping in the API layer and reuse it across endpoints.

```csharp
return result.Match<IResult>(player => Results.Ok(player), error => error.Code switch
{
    "Player.NotFound" => Results.Problem(statusCode: 404, title: error.Description),
    "Player.Duplicate" => Results.Problem(statusCode: 409, title: error.Description),
    _ => Results.Problem(statusCode: 500)
});
```

### Exceptions in result-based solutions

Reserve exceptions for unexpected failures, programmer errors and broken
invariants. Return an error for expected outcomes such as a missing player.

```csharp
// ✅ Specific, and only for the genuinely exceptional
ArgumentNullException.ThrowIfNull(player);
ArgumentOutOfRangeException.ThrowIfNegative(quantity);

// ✅ Preserve the stack trace when rethrowing
catch (DbUpdateException ex)
{
    _logger.LogError(ex, "Failed to persist player {PlayerId}", id);
    throw;              // not `throw ex;`
}

// ❌ Never
throw new Exception("something went wrong");        // always a specific type
throw new PlayerNotFoundException(id);              // business flow → PlayerErrors.NotFound
catch (Exception ex) { /* swallowed */ }
```

- **Don't catch what you can't handle** — let it reach the global handler
- **Log then rethrow, OR handle** — never both, or you double-log

### Global exception middleware

Keep existing middleware and response formats. For new APIs, use `IExceptionHandler` (net8.0+) registered via `AddExceptionHandler`, or
`UseExceptionHandler` on older targets.

- Map unhandled exceptions centrally using the agreed response format
- Map per exception type; never leak stack traces or internal detail to clients
- Return `500` for the genuinely unexpected — a handled business failure never gets here
