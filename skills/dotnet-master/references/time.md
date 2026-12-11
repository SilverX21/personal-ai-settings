## Time — `DateTime`, `DateTimeOffset`, `TimeProvider`

### Choosing the type

| Use | Type |
|---|---|
| An instant in time (created, expires, logged) | `DateTimeOffset` — carries the offset, unambiguous |
| A calendar date with no time (birthday, check-in) | `DateOnly` — no fake midnight |
| A wall-clock time with no date (opening hours) | `TimeOnly` |
| A duration | `TimeSpan` |
| A future local time in a named zone (scheduling, recurrence) | Store the local time **plus the IANA zone id**, resolve with `TimeZoneInfo` |

Persist instants in **UTC**. Convert to a user's zone only at the presentation edge.
`DateTime` with `Kind` is legacy — prefer `DateTimeOffset` for new code, and never let a
`DateTime.Kind` of `Unspecified` cross a boundary.

A UTC instant is not enough for future events: "09:00 next March in Lisbon" must survive a
DST rule change, which only the zone id preserves.

### `TimeProvider` (net8.0+) — inject the clock

Reading `DateTime.UtcNow` directly inside business logic makes that logic untestable —
you cannot write a test for "expires after 30 days" without waiting or hacking the system
clock. Depend on `TimeProvider` instead.

```csharp
// ✅ Injected clock — testable
public class SubscriptionService(TimeProvider timeProvider)
{
    public bool IsExpired(Subscription subscription) =>
        subscription.ExpiresAt <= timeProvider.GetUtcNow();
}

// Registration
builder.Services.AddSingleton(TimeProvider.System);

// Test — Microsoft.Extensions.TimeProvider.Testing
var time = new FakeTimeProvider(DateTimeOffset.Parse("2026-01-01T00:00:00Z"));
var sut  = new SubscriptionService(time);
time.Advance(TimeSpan.FromDays(31));
sut.IsExpired(subscription).ShouldBeTrue();
```

`TimeProvider` also abstracts the things that are otherwise untestable:

```csharp
await Task.Delay(TimeSpan.FromMinutes(5), timeProvider, cancellationToken);
using var timer = timeProvider.CreateTimer(callback, state, dueTime, period);
```

**Use `TimeProvider` for:** expiry and TTL logic, scheduling, retry/backoff, timers,
delays, audit timestamps, and any time-dependent branch you want to test.

**Don't bother for:** logging timestamps (the logger stamps them), `[CreatedAt]` columns
the database defaults, or one-off scripts. `TimeProvider` replaces *ambient clock reads in
logic under test* — it does not replace `DateTime`/`DateTimeOffset` as types.

For a project below net8.0, use a small `IClock` interface with the same shape, and
migrate to `TimeProvider` when the target moves.
