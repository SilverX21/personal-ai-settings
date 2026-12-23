---
name: dotnet-master
description: >
  .NET and C# engineering standards. Load for any .NET or C# task — APIs, architecture,
  code review, EF Core, testing, project configuration, packaging, or deployment of a
  .NET application. Triggers on .NET, C#, ASP.NET Core, EF Core, Minimal APIs, MSBuild,
  NuGet, xUnit, or any .NET SDK topic, and on .NET project files (.cs, .csproj, .sln,
  .slnx, Directory.Build.props, Directory.Packages.props, global.json, NuGet.config).
  Not a general-purpose software-engineering skill — do not load it for work that is not
  .NET.
metadata:
  works-with: dotnet-architect, dotnet-implementer, dotnet-tester, dotnet-reviewer, dotnet-security
---

# .NET Master

Engineering standards for .NET applications and libraries.

## Scope

**In scope.** C#, F#/VB when part of a .NET solution, the .NET SDK and CLI, ASP.NET Core,
EF Core, MSBuild, NuGet, .NET analyzers, and the files that configure them: `*.cs`,
`*.csproj` / `*.fsproj` / `*.vbproj`, `*.sln` / `*.slnx`, `Directory.Build.props`,
`Directory.Build.targets`, `Directory.Packages.props`, `global.json`, `NuGet.config`, and
`.editorconfig` rules that apply to .NET.

**Out of scope.** A .NET repository legitimately contains TypeScript, SQL, Dockerfiles,
YAML, Terraform, and shell scripts. Read them when you need to understand how the .NET
project is built, configured, tested, or deployed — **never analyze, reformat, lint, or
"fix" them under these standards.** They have their own.

**Modification boundary.** Change a file only when the task requires it. Identify the
project first, then the files that matter. Never edit a file merely because it turned up
in a search, and never touch generated output (`bin/`, `obj/`, `*.g.cs`, `*.Designer.cs`).

---

## Version awareness — read this before recommending anything

These standards describe **.NET 10 / C# 14**. Projects on older versions are normal and
not defects.

1. **Check the target before advising.** Read `TargetFramework(s)` and `LangVersion` from
   the `.csproj`, plus `Directory.Build.props` and `global.json`. When they disagree, the
   project file wins for the project; `global.json` pins the SDK.
2. **Never recommend an API the target framework doesn't have.** `TimeProvider` needs
   net8.0+; `ExecuteUpdateAsync` needs EF Core 7+; C# 14 extension members need
   `LangVersion` 14.
3. **Don't propose a framework upgrade** unless the task asks for one or the target is out
   of support. Say what the upgrade would buy, then let the owner decide.
4. **Name the version** whenever guidance is version-sensitive ("EF Core 8+", "net9.0+").
5. **Never recommend anything prerelease.** Preview/experimental **APIs** ship inside the
   stable SDK and are opt-in per feature — flag them as preview and let the owner choose.
   Prerelease **NuGet packages** are a different matter: they are forbidden outright (see
   NuGet policy in `references/project-build.md`). Don't blur the two.
6. **Prefer official Microsoft documentation** for version-sensitive behavior over blog
   posts or memory.

---

## Core Principles

- **Separation of Concerns** — the primary structural principle. Each unit owns one
  responsibility: HTTP/transport, application/use-case logic, domain rules, persistence,
  external integrations, configuration, and cross-cutting concerns stay distinct and
  depend inward. SoC is about **boundaries, not folder count** — it does not mandate Clean
  Architecture, Vertical Slice, CQRS, or DDD. Achieve it with the least structure the
  problem needs.
- **SOLID** — with SRP and DIP doing most of the work in practice
- **KISS** — the simplest design that satisfies the requirement
- **YAGNI** — no speculative extensibility, no abstraction with one implementation
- **DRY** — with judgment; some duplication beats the wrong abstraction
- **Fail Fast** — validate at trust boundaries and reject bad input immediately.
  Preserve the existing error contract for business failures. Throw for programmer
  errors and broken invariants (see `references/error-handling.md`).
- **Boy Scout Rule** — scoped to the files the task already touches

### Avoid over-engineering

Do not add an interface with one implementation, a repository that only wraps
`DbContext`, a mediator for in-process calls, a mapper for two properties, or a new
project to hold three classes. Each layer must earn its place by removing real coupling
or enabling a test you otherwise couldn't write.

---

## Stack defaults

Sensible defaults, **not requirements** — a project's existing choices win.

| Concern | Default | Note |
|---|---|---|
| Runtime / language | .NET 10 / C# 14 | Respect the project's actual target |
| Database | PostgreSQL or SQL Server | Whatever the project already uses |
| Logging | `Microsoft.Extensions.Logging` | Serilog when structured sinks are needed |
| Validation | FluentValidation, or `IValidatableObject` / DataAnnotations for simple cases | |
| Result type | `ErrorOr` | Choose a minimal custom `Result<T>` for a dependency-free solution |
| Resilience | `Microsoft.Extensions.Http.Resilience` | Wraps Polly; prefer it over raw Polly for HTTP |
| Testing | xUnit + NSubstitute + Testcontainers | See `references/testing.md` |

---

## Project Structure & Naming

### Naming Convention
Always derive project names from the `.sln`/`.slnx` filename:
```
CodeLab.HelloWorld.slnx
├── CodeLab.HelloWorld.Api
├── CodeLab.HelloWorld.Application
├── CodeLab.HelloWorld.Domain
├── CodeLab.HelloWorld.Infrastructure
└── CodeLab.HelloWorld.Tests
```

### Architecture Selection

Separation of Concerns is the requirement. A named architecture is one way to get it, not
the goal. Start at the smallest structure that separates the concerns this project
actually has, and add structure only when a concrete pressure demands it.

| Pressure you actually have | Structure that answers it |
|---|---|
| CRUD over a few tables | One project. Separate endpoint / service / data access as classes, not projects. |
| Business rules worth protecting from EF and HTTP | Split the domain out; keep infrastructure behind interfaces it defines |
| Many independent features, low shared logic | Vertical slices — one folder per feature, plain handlers |
| Read and write models genuinely diverge | CQRS on the paths where they diverge, not repo-wide |
| A rich, invariant-heavy domain | DDD tactical patterns where the invariants live |

Clean Architecture, Hexagonal/Onion, Vertical Slice and DDD are all acceptable. What is
not acceptable is adopting one wholesale before the pressure exists.

**Signals you have over-engineered:** projects that only pass calls through, an interface
per class, a mediator dispatching to a single handler, DTOs that mirror entities field for
field. Collapse them.

**Mediator libraries** (MediatR, WolverineFx): use only for what they uniquely provide —
messaging, queuing, out-of-process dispatch, or pipeline behaviors you actually use.
In-process request/response is a method call.

---

## Project & Build Configuration

Full rules: `references/project-build.md`. Load for csproj, Directory.Build.props, Directory.Packages.props, global.json, NuGet config, analyzers, packaging.

---

## C# Code Style

```csharp
// ✅ var preferred
var players = await _repository.GetAllAsync(cancellationToken);

// ✅ File-scoped namespaces
namespace CodeLab.HelloWorld.Api.Endpoints;

// ✅ Primary constructors
public class PlayerService(IPlayerRepository repository, ILogger<PlayerService> logger);

// ✅ Records for DTOs, request bodies, EF projections, Dapper results
public record CreatePlayerRequest(string Name, string Email);
public record PlayerDto(Guid Id, string Name, string Email);

// ✅ Pattern matching
var result = player switch
{
    { IsActive: true } => Results.Ok(player),
    _ => Results.NotFound()
};

// ✅ Nullable reference types enabled
<Nullable>enable</Nullable>

// ✅ Global usings + file-scoped namespaces — less noise
// ✅ readonly and init for immutability by default
// ✅ DateTimeOffset over DateTime
// ✅ DateOnly for date-only business fields (check-in/check-out) — no fake midnight times
// ✅ decimal for money
// ✅ Guid for IDs
```

**Never use:**
- `object` or `dynamic` types
- Magic numbers or strings — use a `Constants` class
- `async void` — always `async Task`
- `.Result` or `.Wait()` on async code
- Generic exceptions — always specific, always handled in global handler

---

## Async

- **Async all the way down** — endpoint → service → repository → DB
- **Always flow `CancellationToken`** through the entire chain
- **No `async void`** — use `async Task`. The one exception is an event handler, which
  must then catch everything inside; an escaping exception there kills the process.
- **No `.Result` / `.Wait()` / `.GetAwaiter().GetResult()`** — always `await`
- **No fire-and-forget** without exception handling. Background work belongs in an
  `IHostedService` / `BackgroundService`, not a discarded `Task`.

### `ConfigureAwait` — depends on the project type

| Project | Guidance |
|---|---|
| ASP.NET Core app | Omit it. There is no synchronization context, so it does nothing. |
| **Class library** | Use `ConfigureAwait(false)` — the library cannot know its caller has no context. This is Microsoft's guidance and is **not** an anti-pattern. |

```csharp
// ✅ Correct async pattern
public async Task<PlayerDto?> GetPlayerAsync(Guid id, CancellationToken cancellationToken)
{
    return await _context.Players
        .AsNoTracking()
        .Where(p => p.Id == id)
        .Select(p => new PlayerDto(p.Id, p.Name, p.Email))
        .FirstOrDefaultAsync(cancellationToken);
}
```

### Parallel and hot paths

```csharp
// ✅ Independent work in parallel — start both, then await
var playersTask = _playerRepo.GetAllAsync(cancellationToken);
var teamsTask   = _teamRepo.GetAllAsync(cancellationToken);
await Task.WhenAll(playersTask, teamsTask);
var players = await playersTask;
var teams   = await teamsTask;

// ✅ ValueTask<T> for hot paths that usually complete synchronously (e.g. a cache hit).
//    Await it exactly once, never store it.
public ValueTask<Player?> GetCachedPlayerAsync(Guid id, CancellationToken cancellationToken);

// ✅ await using for IAsyncDisposable
await using var stream = new FileStream(path, FileMode.Open);
```

`Task.WhenAll` surfaces only the first exception when awaited directly — inspect
`task.Exception` or await each task when you need all of them.

---

## Time — `DateTime`, `DateTimeOffset`, `TimeProvider`

Full rules: `references/time.md`. Load when handling dates, times, time zones, clocks or timers.

---

## API Design — Minimal APIs

### Auto-registration via IEndpoint
```csharp
// Interface
public interface IEndpoint
{
    void MapEndpoints(IEndpointRouteBuilder app);
}

// Implementation
public class GetPlayerEndpoint : IEndpoint
{
    public void MapEndpoints(IEndpointRouteBuilder app)
    {
        app.MapGet("/api/v1/players/{id:guid}", HandleAsync)
           .WithName("GetPlayer")
           .WithTags("Players")
           .Produces<PlayerDto>()
           .ProducesProblem(404);
    }

    private static async Task<IResult> HandleAsync(
        Guid id,
        IPlayerService service,
        CancellationToken cancellationToken)
    {
        var player = await service.GetPlayerAsync(id, cancellationToken);
        return player is null ? Results.NotFound() : Results.Ok(player);
    }
}

// Registration at startup
builder.Services.AddEndpoints(typeof(Program).Assembly);
app.MapEndpoints();
```

### URL Versioning
Always with the `/api` prefix:
```
GET /api/v1/players
GET /api/v2/players
```

### HTTP Status Codes — be precise
- `200 OK`, `201 Created`, `204 No Content`
- `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`
- `404 Not Found`, `409 Conflict`, `422 Unprocessable Entity`
- `500 Internal Server Error`

### Always
- Preserve the API error format. Default to `ProblemDetails` for new APIs.
- Validate every request at the boundary. Follow the project’s validation approach (see Stack defaults).
- Document with **OpenAPI + Scalar**
- Use **records** for all request bodies
- Implement `/health` and `/ready` health checks
- Apply rate limiting (built-in .NET 7+)

---

## Error Handling

Read `references/error-handling.md` before designing or reviewing error handling.
Check the affected interfaces, callers and tests first. Preserve existing response
types, exceptions and HTTP mappings. If documentation conflicts with the code,
flag the difference and ask before changing the contract.

For a new solution, default to `ErrorOr<T>` when approved or choose a minimal
custom `Result<T>` by preference or dependency policy. Use one result pattern.
Examples below assume ErrorOr unless stated otherwise.

---

## Database & EF Core

### Always
```csharp
// ✅ AsNoTracking for reads
var players = await _context.Players.AsNoTracking().ToListAsync(cancellationToken);

// ✅ Project to records — never return full entities
.Select(p => new PlayerDto(p.Id, p.Name, p.Email))

// ✅ Async always
await _context.SaveChangesAsync(cancellationToken);

// ✅ Batch operations (EF 7+)
await _context.Players
    .Where(p => p.IsInactive)
    .ExecuteDeleteAsync(cancellationToken);
```

### Never
```csharp
// ❌ SaveChanges inside loops
foreach (var player in players)
{
    _context.Players.Add(player);
    await _context.SaveChangesAsync(cancellationToken); // ← NEVER
}

// ✅ Save once after loop
_context.Players.AddRange(players);
await _context.SaveChangesAsync(cancellationToken);
```

### EF Core + Dapper Together
- **EF Core** — writes, simple reads, CRUD, change tracking
- **Dapper** — complex reporting queries, bulk reads, raw performance
- Both use **records** for projections/results

### Migrations
- EF Core migrations only
- Never hand-edit production schema
- Always backup before migrating production
- Scope `DbContext` per request (ASP.NET Core default)

### Repository Pattern
- Use when it adds real value (testing, swappable source, bounded context)
- Skip when it's just a 1:1 wrapper over `DbContext`
- Never return `IQueryable` from repositories — leaks DB concerns

---

## Configuration & Secrets

```csharp
// ✅ IOptions with startup validation
builder.Services.AddOptions<DatabaseOptions>()
    .BindConfiguration("Database")
    .ValidateDataAnnotations()
    .ValidateOnStart(); // ← always validate on start

// ✅ Never hardcode secrets in appsettings.json
// Production secrets — match the target cloud:
//   Azure → Azure Key Vault + Azure App Configuration
//   AWS   → AWS Secrets Manager + Systems Manager Parameter Store
// Local → User Secrets
```

---

## Logging — Serilog

```csharp
Log.Logger = new LoggerConfiguration()
    .WriteTo.Console(outputTemplate: "[{Level:u3}] {Timestamp:yyyy-MM-dd HH:mm:ss} - {Message:lj}{NewLine}{Exception}")
    .WriteTo.Seq("http://localhost:5341") // structured JSON
    .CreateLogger();

// ✅ Structured logging always
Log.Information("Player {PlayerId} created", id);

// ❌ Never log sensitive data
// No tokens, passwords, or PII in logs
```

- Console → human-readable plain text (local dev): `[LEVEL] yyyy-MM-dd HH:mm:ss - message`, exception on a new line
  - e.g. `[ERR] 2026-06-26 13:30:31 - Failed to load player` followed by the exception on the next line
- Seq → structured JSON (queryable)
- **OpenTelemetry** for distributed tracing
- Always log **Correlation IDs**. With `Microsoft.Extensions.Logging.ILogger`, use a
  scope to carry a request ID across related entries. Enable scope capture in the provider.

```csharp
using (logger.BeginScope("Request {RequestId}", requestId))
{
    logger.LogInformation("Player {PlayerId} created", id);
}
```

- Use correct log levels: Trace/Debug/Info/Warning/Error/Critical

---

## Testing

Full rules: `references/testing.md`. Load when writing or reviewing tests (xUnit v3, NSubstitute, Testcontainers, Shouldly).

---

## Security

- **Use the platform's auth**, don't build your own — ASP.NET Core Identity, an OIDC
  provider, or JWT bearer, whichever fits. Never hand-roll password hashing or token
  signing.
- **Passwords:** ASP.NET Core Identity's hasher, or Argon2/PBKDF2 with a per-user salt.
  Plain `HMACSHA256` is for signing/HMAC, **not** for storing passwords.
- **Never** hardcode secrets — a managed secret store in prod (Azure Key Vault, AWS
  Secrets Manager, or the platform equivalent), User Secrets locally
- **Always** parameterize SQL (EF Core / Dapper handle this)
- **HTTPS** everywhere — redirect HTTP, set HSTS
- **CORS whitelist** — never `AllowAnyOrigin()` in production
- **Sanitize logs** — no tokens, passwords, PII
- Keep dependencies updated: `dotnet list package --vulnerable`
- Principle of least privilege — users and app credentials

---

## Packages Reference

Starting points, not mandates. **Prefer what the platform already gives you** — a package
must earn its place. An existing project's choices always win over this table.

| Purpose | Default | In the box already? |
|---|---|---|
| Result pattern | **ErrorOr** or a minimal custom `Result<T>` | no |
| Validation | FluentValidation | DataAnnotations covers simple cases |
| Logging | `Microsoft.Extensions.Logging`; Serilog for richer sinks | yes |
| Tracing / metrics | OpenTelemetry | yes (`System.Diagnostics`) |
| HTTP resilience | `Microsoft.Extensions.Http.Resilience` (wraps Polly) | yes, as a MS package |
| Serialization | `System.Text.Json` + source generation | yes |
| API docs | `Microsoft.AspNetCore.OpenApi`, rendered by Scalar or Swagger UI | yes (OpenAPI) |
| Testing | xUnit, NSubstitute, Testcontainers, Shouldly/`Assert` | no |
| Fake data | Bogus | no |
| Mapping | Hand-written, or a source-generated mapper (Mapperly, Facet) | — |

**Mapping:** a record projection written by hand is usually clearer and faster than any
mapper. Reach for a source-generated mapper only when the mappings are numerous and dull.
Avoid reflection-based mappers — they defeat trimming and hide breaking changes.

### Serialization

```csharp
// ✅ Source-generated context — faster, allocation-free, and trim/AOT-safe
[JsonSerializable(typeof(PlayerDto))]
internal partial class AppJsonContext : JsonSerializerContext;

builder.Services.ConfigureHttpJsonOptions(o =>
    o.SerializerOptions.TypeInfoResolverChain.Insert(0, AppJsonContext.Default));
```

Reflection-based `System.Text.Json` still works, but source generation is the default for
new code and is **required** under trimming or Native AOT.

### Trimming and Native AOT

Only relevant if you actually publish trimmed or AOT (small containers, fast cold start,
CLI tools). When you do: set `<PublishTrimmed>` / `<PublishAot>`, use source-generated
JSON and logging, and expect reflection-heavy libraries (many mappers, some ORMs and DI
extensions) to break. Minimal APIs support AOT; MVC does not. Don't enable it
speculatively — it constrains every library choice downstream.

---

## Constants — Never Magic Values

```csharp
// ✅ Always
public static class PlayerConstants
{
    public const int MaxNameLength = 100;
    public const string DefaultRole = "Player";
    public const int MaxPageSize = 50;
}

// ❌ Never
if (name.Length > 100) // what is 100?
```

---

## Anti-Patterns — Never Do These

See full list in references/antipatterns.md

**Critical ones:**
- ❌ God Service / Fat Controller — one thing does too much
- ❌ Anemic Domain Model — entities as property bags
- ❌ N+1 queries — use `Include` or projections
- ❌ `SaveChanges` inside loops
- ❌ Magic numbers/strings
- ❌ `object` or `dynamic`
- ❌ Generic exceptions
- ❌ `.Result` / `.Wait()`
- ❌ `async void`
- ❌ Secrets in `appsettings.json`
- ❌ `new HttpClient()` — use `IHttpClientFactory`
- ❌ Returning domain entities from controllers — use DTOs/records
- ❌ Lazy loading by default in EF Core
- ❌ Long-lived `DbContext`
- ❌ Static everything — makes testing hell
- ❌ Service Locator pattern — use constructor injection
- ❌ *Two* result types in one solution — reuse the established type
- ❌ Throwing for expected failures in a result-based contract
- ❌ Wildcard or prerelease NuGet versions — pin the latest stable

---

## CI/CD & DevOps

- **GitHub Actions** for CI/CD
- **Docker** for containerization
- **Docker Compose** for multi-container local dev
- **.NET Aspire** for microservices orchestration when needed
- **Cloud** — Azure (Key Vault, App Configuration, App Service) **or** AWS (ECS, Secrets Manager, Parameter Store); pick per project
- Conventional commits: `feat:`, `fix:`, `refactor:`
- Small PRs, code reviews with security + perf checklist
- ADRs for architecture decisions
- README with how to run, test, deploy

---

## Naming & Style

- **PascalCase** for Types, Methods, Properties — standard .NET conventions
- **camelCase** for locals and parameters
- **`_camelCase`** for private fields
- **`I` prefix** for interfaces — `IUserRepository`, not `UserRepositoryInterface`
- **No Hungarian Notation** — no `strName`, `intCount`
- **Async methods end with `Async`** — `GetUserAsync`, not `GetUser`
- **Booleans read like questions** — `IsActive`, `HasPermission`, `CanExecute`
- **Avoid abbreviations** — write `user`, not `usr`; `manager`, not `mgr`
- **Don't encode type in name** — `users`, not `userList`

---

## Method & Class Design

- **Methods ~20 lines max** — longer means it's doing too much
- **Max 3-4 parameters** — more than that, use a parameter object/record
- **Return early** — guard clauses beat nested ifs
- **One level of abstraction per method** — don't mix high-level and low-level
- **No output parameters** — use tuples or records for multiple return values
- **No boolean flags as parameters** — `Save(user, true, false)` is unreadable; split methods or use enums
- **Constructor should just assign** — no heavy logic, no I/O, no side effects
- **Prefer immutability** — `readonly` fields, `init` setters, records

```csharp
// ✅ Guard clauses
public async Task<ErrorOr<PlayerDto>> UpdatePlayerAsync(Guid id, UpdatePlayerRequest request, CancellationToken cancellationToken)
{
    if (id == Guid.Empty) return PlayerErrors.InvalidId;
    if (request is null) return PlayerErrors.RequestRequired;

    var player = await _context.Players.FindAsync([id], cancellationToken);
    if (player is null) return PlayerErrors.NotFound;

    // happy path here
}
```

---


## Null Handling

```csharp
// ✅ Nullable reference types — project-wide
<Nullable>enable</Nullable>
<TreatWarningsAsErrors>true</TreatWarningsAsErrors>

// ✅ Null-coalescing
var name = player?.Name ?? "Unknown";
player ??= new Player();

// ✅ is not null reads better
if (player is not null) { }

// ❌ Avoid default! — silences compiler but lies to your team
Player player = default!;
```

---

## Collections & LINQ

```csharp
// ✅ Right collection for the job
List<T>              // ordered, index access
HashSet<T>           // uniqueness
Dictionary<K,V>      // lookups

// ✅ Read-only on public APIs
IReadOnlyList<T>
IReadOnlyDictionary<K,V>

// ✅ Any() over Count() > 0 — short-circuits
if (players.Any()) { }

// ✅ Materialize when iterating twice
var list = query.ToList();

// ✅ SingleOrDefault when "exactly one" is a contract
var player = await _context.Players.SingleOrDefaultAsync(p => p.Id == id, cancellationToken);

// ✅ Collection expressions (.NET 8+)
int[] ids = [1, 2, 3];
```

- **Avoid LINQ in hot paths** — allocations and delegate overhead; use `for`/`foreach`
- **Break long LINQ chains** into named variables for readability
- **Select projections in EF** — never load full entities you don't need

---

## Dependency Injection

```csharp
// ✅ Constructor injection by default (primary constructors)
public class PlayerService(IPlayerRepository repository, ILogger<PlayerService> logger);

// ✅ Right lifetime
services.AddSingleton<ITokenHasher, TokenHasher>();   // stateless
services.AddScoped<IPlayerService, PlayerService>();  // per request
services.AddTransient<IEmailSender, EmailSender>();   // cheap, stateless

// ❌ Never inject Scoped into Singleton — captive dependency
// Use IServiceScopeFactory if needed

// ✅ IOptions for config
services.AddOptions<JwtOptions>()
    .BindConfiguration("Jwt")
    .ValidateDataAnnotations()
    .ValidateOnStart();

// ✅ IOptionsSnapshot<T> (scoped) for reload without restart;
//    IOptionsMonitor<T> when a singleton needs to observe changes
```

### Keyed services (net8.0+)

Several implementations of one interface, chosen by key — replaces the hand-rolled
factory/switch that used to be necessary.

```csharp
services.AddKeyedScoped<IPaymentProvider, StripeProvider>("stripe");
services.AddKeyedScoped<IPaymentProvider, PayPalProvider>("paypal");

public class CheckoutService([FromKeyedServices("stripe")] IPaymentProvider provider);
```

Use it when the key is genuinely static. When the key is chosen at runtime from data,
inject `IServiceProvider` and call `GetRequiredKeyedService`, or keep a small explicit
factory — that stays easier to test.

### Validate the container

`ValidateOnBuild` + `ValidateScopes` turn captive dependencies and missing registrations
into startup failures instead of production surprises. Both are on by default in
Development; enable them everywhere.

```csharp
builder.Host.UseDefaultServiceProvider(o =>
{
    o.ValidateOnBuild = true;
    o.ValidateScopes  = true;
});
```

---


## Advanced EF Core Patterns

```csharp
// ✅ HasQueryFilter for multi-tenancy — auto-filter by TenantId
protected override void OnModelCreating(ModelBuilder builder)
{
    builder.Entity<Player>().HasQueryFilter(p => p.TenantId == _tenantId);
}

// ✅ Compiled queries for hot read paths
private static readonly Func<AppDbContext, Guid, Task<PlayerDto?>> GetPlayerQuery =
    EF.CompileAsyncQuery((AppDbContext ctx, Guid id) =>
        ctx.Players
           .Where(p => p.Id == id)
           .Select(p => new PlayerDto(p.Id, p.Name, p.Email))
           .FirstOrDefault());

// ✅ Owned types for value objects
builder.Entity<Player>().OwnsOne(p => p.Address);

// ✅ Specifications or IQueryable extension methods for reusable queries
public static IQueryable<Player> ActivePlayers(this IQueryable<Player> query)
    => query.Where(p => p.IsActive);
```

---

## Multi-Tenancy

- **Tenant resolution middleware** — extract `X-Tenant-Id` once, store in scoped service
- **Tenant-aware DbContext** — inject tenant, apply global query filters
- **Tenant validation in auth** — token must match tenant header
- **Audit everything tenant-scoped** — like `API.TokenAudit`
- **Per-tenant rate limiting** — don't let one tenant DoS another

```csharp
// ✅ Scoped tenant context
public class TenantContext(IHttpContextAccessor accessor)
{
    public Guid TenantId => Guid.Parse(
        accessor.HttpContext!.Request.Headers["X-Tenant-Id"].ToString());
}
```

> **Defense in depth:** `HasQueryFilter` is a convenience, not the security boundary. For hard
> isolation, enforce it in the database (e.g. PostgreSQL Row-Level Security with a
> per-connection tenant setting) so a missed filter can't leak cross-tenant data.

> **Architectural angle:** Vertical Slice Architecture evolves into a Modular Monolith —
> modules talk via public contracts, never internal implementations, with schema-per-module
> as the database boundary.

---


## Code Smells to Watch

- **Long parameter lists** — group into a record/object
- **Switch on type** — probably needs polymorphism or pattern matching
- **Comments explaining *what*** — code should be self-explanatory; comments explain *why*
- **TODOs older than a sprint** — do it or delete it
- **Methods that lie** — `GetUser()` that also updates state; name it honestly
- **Temporal coupling** — methods that must be called in order without compiler enforcement
- **Train wrecks** — `obj.A().B().C().D()` — Law of Demeter violation

---

---

## Concurrency & Threading

```csharp
// ✅ SemaphoreSlim for async-friendly locking
private readonly SemaphoreSlim _lock = new(1, 1);
await _lock.WaitAsync(cancellationToken);
try { /* critical section */ }
finally { _lock.Release(); }

// ✅ Interlocked for simple counters
Interlocked.Increment(ref _count);

// ✅ Channel<T> for producer/consumer
var channel = Channel.CreateUnbounded<PlayerEvent>();

// ❌ Never lock public objects
lock (this) { } // wrong
lock (_publicList) { } // wrong

// ✅ Private lock object
private readonly object _lock = new();
```

- **Prefer async over threads** — `Task` over `Thread` for I/O
- **Immutability beats locks** — when you can

---

## Modern C# — C# 14

Extension members, the `field` keyword, null-conditional assignment, partial
constructors, implicit span conversions, `nameof` on unbound generics.

Full detail with examples: `references/csharp-14.md` — load it when the task calls for
these features. Gate every one on `LangVersion` 14.


## References

Load on demand — not part of the baseline context.

- `references/antipatterns.md` — full anti-patterns list (load for code review)
- `references/csharp-14.md` — C# 14 language features (load when using them)
- `references/dotnet-cli.md` — dotnet CLI cheat sheet (load for CLI, EF, user-secrets commands)
- `references/error-handling.md` — ErrorOr, custom results, exceptions, ProblemDetails (load when writing or reviewing error handling)
- `references/project-build.md` — csproj, Directory.Build.props, Directory.Packages.props, global.json, NuGet, analyzers, packaging (load for project and build config)
- `references/testing.md` — xUnit v3, NSubstitute, Testcontainers, Shouldly (load when writing or reviewing tests)
- `references/time.md` — dates, times, time zones, clocks, timers (load when handling time)
