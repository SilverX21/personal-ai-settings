## Testing

| Package | Role |
|---|---|
| `xunit.v3` | Test framework |
| `NSubstitute` | Substitutes for boundaries |
| `AutoFixture` | Generates anonymous test data — kills Arrange boilerplate |
| `AutoFixture.AutoNSubstitute` | Turns AutoFixture into an auto-mocking container (NSubstitute-backed) |
| `AutoFixture.Xunit3` | `[Theory, AutoData]` / `[InlineAutoData]` for **xUnit v3** |
| `Testcontainers` | Real dependencies in Docker for integration tests |
| `Shouldly` | Assertions |

> **Pick the adapter that matches your xUnit major version.** `AutoFixture.Xunit2` is for
> xUnit v2; **`AutoFixture.Xunit3` is the one for xUnit v3**. Mixing them gives a test
> project that compiles but discovers no theories.
>
> **Stay on AutoFixture 4.x.** As of August 2026, 4.x is the stable line
> (`AutoFixture` / `AutoFixture.AutoNSubstitute` 4.18.1, `AutoFixture.Xunit3` 4.19.0);
> **5.0.0 has only ever shipped as `-preview`**, so it is barred by the NuGet policy in `project-build.md`.
> Minor-version skew *between* AutoFixture family packages is normal — don't force them to
> a single version. 4.x targets netstandard2.0/net8.0 and runs fine on .NET 10.

### Auto-mocking with AutoFixture + NSubstitute

```csharp
// Option A — explicit fixture, full control
var fixture = new Fixture().Customize(new AutoNSubstituteCustomization
{
    ConfigureMembers = true   // substitute members return AutoFixture-generated values
});
var repository = fixture.Freeze<IPlayerRepository>();  // same instance the SUT receives
var sut = fixture.Create<PlayerService>();             // dependencies auto-substituted

// Option B — declarative, via a reusable attribute
public class AutoNSubstituteDataAttribute()
    : AutoDataAttribute(() => new Fixture().Customize(new AutoNSubstituteCustomization()));

[Theory, AutoNSubstituteData]
public async Task GetPlayer_WhenMissing_ReturnsNotFound(
    [Frozen] IPlayerRepository repository,   // [Frozen] = the instance the SUT gets
    PlayerService sut,                        // built with the frozen substitute
    Guid playerId)                            // anonymous data, no hand-written setup
{
    repository.GetAsync(playerId, Arg.Any<CancellationToken>()).Returns((Player?)null);

    var result = await sut.GetAsync(playerId, CancellationToken.None);

    result.IsError.ShouldBeTrue();
}
```

`[Frozen]` is the piece that matters: it pins one instance for a type so the substitute you
configure is the same one injected into the SUT. Without it you configure a different
object than the code under test uses.

**Where AutoFixture pays off:** wide constructors, DTOs with many properties, and values the
test doesn't care about. **Where to skip it:** when the specific value *is* the point —
write the literal, so the test reads as its own documentation.

```csharp
// ✅ Arrange-Act-Assert always
public async Task GetPlayer_WhenExists_ReturnsPlayerDto()
{
    // Arrange
    var playerId = Guid.NewGuid();
    var expected = new PlayerDto(playerId, "Silver", "silver@test.com");
    _repository.GetByIdAsync(playerId, Arg.Any<CancellationToken>())
               .Returns(expected);

    // Act
    var result = await _service.GetPlayerAsync(playerId, CancellationToken.None);

    // Assert
    result.ShouldNotBeNull();
    result.Name.ShouldBe("Silver");
}
```

### Rules
- Test **behavior**, not implementation — tests must survive refactors
- **Unit tests** — mock boundaries (external APIs), not internals
- **Integration tests** — `WebApplicationFactory` + Testcontainers (real PostgreSQL in Docker)
- Use **AutoFixture** for values the test doesn't care about; write literals for the ones it does
- No flaky tests — no time-dependent or order-dependent tests. Inject `TimeProvider`
  instead of reading the clock, and never `Thread.Sleep` to wait for something.
- **When** tests get written (before, after, alongside) is a team choice, not a rule here.
  What matters is that the failure paths are covered before the change ships.
