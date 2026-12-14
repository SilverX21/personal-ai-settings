## Error Handling — ErrorOr

Business/domain failures are **values, not exceptions**. Use `ErrorOr<T>` end-to-end.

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

- **Never throw for business flow control** — no `PlayerNotFoundException`, no `DuplicateEmailException`
- Exceptions are for the **unexpected only** — infrastructure failures and bugs
- **One result type per solution.** The rule is consistency, not the brand.

### When `ErrorOr` isn't available

Some projects can't take the dependency — an approval process, an air-gapped feed, a
policy against third-party packages. That's a legitimate reason to hand-roll, and the
fallback is a **minimal** result type, not a framework.

```csharp
public readonly record struct Error(string Code, string Description);

public readonly struct Result<T>
{
    private readonly T? _value;
    private Result(T value)   { _value = value; Error = null; IsError = false; }
    private Result(Error err) { _value = default; Error = err; IsError = true; }

    public bool IsError { get; }
    public Error? Error { get; }
    public T Value => IsError
        ? throw new InvalidOperationException("No value on a failed result.")
        : _value!;

    public static Result<T> Ok(T value)     => new(value);
    public static Result<T> Fail(Error err) => new(err);

    public static implicit operator Result<T>(T value)   => Ok(value);
    public static implicit operator Result<T>(Error err) => Fail(err);

    public TOut Match<TOut>(Func<T, TOut> onSuccess, Func<Error, TOut> onError) =>
        IsError ? onError(Error!.Value) : onSuccess(_value!);
}
```

Keep it to that shape: implicit conversions so returns stay terse, and `Match` so
endpoints map to `ProblemDetails` the same way. **Don't** grow it into a full monad —
no `Bind`, `Then`, `Tap`, or `Map` chains unless the codebase genuinely uses them.

**Decide once, at the solution level.** Two result types in one codebase is worse than
either alone. If `ErrorOr` is already present, use it and delete the hand-rolled one.

### Exceptions — the unexpected only

Anything a caller could reasonably expect is an `Error` value. Exceptions are for
programmer mistakes, broken invariants, and infrastructure failures.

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

- **No custom exceptions for domain errors** — "not found" is an `Error`, not a `throw`
- **Don't catch what you can't handle** — let it reach the global handler
- **Log then rethrow, OR handle** — never both, or you double-log

### Global exception middleware

Use `IExceptionHandler` (net8.0+) registered via `AddExceptionHandler`, or
`UseExceptionHandler` on older targets.

- One place maps unhandled exceptions to `ProblemDetails`
- Map per exception type; never leak stack traces or internal detail to clients
- Return `500` for the genuinely unexpected — a handled business failure never gets here
