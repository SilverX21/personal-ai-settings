## Project & Build Configuration

Repo-wide settings belong in repo-wide files. Copy-pasting the same property into twenty
`.csproj` files is the MSBuild equivalent of not having a constant.

| File | Scope | Holds |
|---|---|---|
| `global.json` | Repo | SDK version pin + `rollForward` policy |
| `Directory.Build.props` | All projects below it | `TargetFramework`, `LangVersion`, `Nullable`, analyzers |
| `Directory.Build.targets` | All projects below it | Custom targets, conditional tweaks |
| `Directory.Packages.props` | Repo | Central Package Management — every package version, once |
| `NuGet.config` | Repo | Feeds and `packageSourceMapping` |
| `.editorconfig` | Repo | Style rules + analyzer severity |
| `*.csproj` | One project | Only what is genuinely project-specific |

### The common baseline

```xml
<!-- Directory.Build.props -->
<Project>
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <LangVersion>14</LangVersion>
    <Nullable>enable</Nullable>
    <ImplicitUsings>enable</ImplicitUsings>
    <TreatWarningsAsErrors>true</TreatWarningsAsErrors>
    <EnableNETAnalyzers>true</EnableNETAnalyzers>
    <AnalysisLevel>latest-recommended</AnalysisLevel>
  </PropertyGroup>
</Project>
```

Each `.csproj` then carries only what differs — its `OutputType`, its `ProjectReference`s,
its `IsPackable`.

### Test projects relax the warning gate

`TreatWarningsAsErrors` belongs on production code. In test projects it mostly fires on
things tests do deliberately — nullability in arrange blocks, unused locals, deliberately
obsolete APIs under test — so it costs time without catching bugs. Turn it off there, and
keep the analyzers running as warnings.

```xml
<!-- tests/Directory.Build.props — sits beside the test projects -->
<Project>
  <!-- Import the root file first, then override it. -->
  <Import Project="$([MSBuild]::GetPathOfFileAbove('Directory.Build.props', '$(MSBuildThisFileDirectory)../'))" />

  <PropertyGroup>
    <TreatWarningsAsErrors>false</TreatWarningsAsErrors>
    <IsPackable>false</IsPackable>
    <!-- Common in tests and not worth failing a build over. -->
    <NoWarn>$(NoWarn);CS1591;CA1707;xUnit1041</NoWarn>
  </PropertyGroup>
</Project>
```

> **Why a folder-scoped file and not `Condition="'$(IsTestProject)' == 'true'"` in the root
> props:** `IsTestProject` is set by `Microsoft.NET.Test.Sdk`, which is imported *after*
> `Directory.Build.props` is evaluated — so that condition is silently false at the moment
> it's read. Either scope by folder as above, or put the override in
> `Directory.Build.targets`, which MSBuild evaluates late enough for `IsTestProject` to
> exist.

### Central Package Management

`Directory.Packages.props` removes version drift between projects — the most common cause
of "builds in the API, fails in Tests".

```xml
<Project>
  <PropertyGroup>
    <ManagePackageVersionsCentrally>true</ManagePackageVersionsCentrally>
  </PropertyGroup>
  <ItemGroup>
    <PackageVersion Include="ErrorOr" Version="2.0.1" />
  </ItemGroup>
</Project>
```

This example assumes the solution already chose ErrorOr. Skip both entries for a custom
`Result<T>`. Projects using ErrorOr reference it without a version: `<PackageReference Include="ErrorOr" />`.

### Pin the SDK

```json
// global.json — <latest-stable-sdk> is a placeholder, see below
{ "sdk": { "version": "<latest-stable-sdk>", "rollForward": "latestFeature", "allowPrerelease": false } }
```

`version` is a **floor, not a target**. Never copy a version from an example or from
memory: look up the latest stable SDK of the target major (`dotnet --list-sdks`,
`dotnet --version`, or the official .NET releases index) and use that. `latestFeature`
then picks the newest installed feature band and patch.

**Never move to a new major version on your own** — SDK, `TargetFramework`, or a package's
major (`latestMajor` rollForward included). A major can carry breaking changes. Before
changing it, stop and give the user a report, then wait for approval:

1. What changes: breaking changes and removed or obsolete APIs, from the official release notes.
2. What it hits in this repo: affected projects, packages and code paths.
3. The upgrade steps, in order, and how to roll back.
4. Risks, and which tests prove it still works.

Minor and patch updates inside the current major need no report.

Without `global.json`, CI and each developer machine can silently build on different SDKs.

### NuGet policy

- **Pin an exact version** — `10.0.1`, never a wildcard (`*`, `2.*`, `10.0.*`)
- **Prereleases are forbidden.** No `-preview`, `-rc`, `-beta`, `-alpha`, `-dev`, or
  nightly — production **and** test projects alike. This is not a default to weigh against
  other factors; it is a hard rule.
  - A package whose only release is a prerelease is **not adoptable**. Use the last stable
    major, or a different package, or write the few lines yourself.
  - "The stable version is old" is not an exception. "The prerelease fixes my bug" is not
    an exception — pin the stable version and work around the bug.
  - The only way in is an explicit, recorded decision by the repo owner in an ADR, naming
    the package, the version, and the removal trigger.
  - Enforce it: `<CentralPackageFloatingVersionsEnabled>false</CentralPackageFloatingVersionsEnabled>`,
    and fail CI on any `-` in a resolved version.
- **`packageSourceMapping`** in `NuGet.config` whenever you use a feed besides nuget.org —
  it is the defense against dependency-confusion attacks
- Update deliberately, not automatically; record intentional pins where the team finds them
- `dotnet list package --vulnerable --include-transitive` in CI

### Analyzers and formatting

- `EnableNETAnalyzers` + `AnalysisLevel` are built in — no package required
- `.editorconfig` carries style and per-rule severity. Escalate a rule to `error` only when
  the team will actually fix it, or `TreatWarningsAsErrors` becomes noise people suppress.
- `dotnet format --verify-no-changes` in CI catches drift
- SonarAnalyzer / Roslynator / Husky.NET / BenchmarkDotNet are optional additions, never
  requirements — add one when it answers a problem you have
