# .NET CLI Cheat Sheet

Day-to-day `dotnet` commands. Tuned for Nuno's setup: multi-project solutions (Api / Application /
Domain / Infrastructure / Tests), PostgreSQL + Npgsql, User Secrets locally.

## Contents
- Tools & templates
- Housekeeping & info
- Workloads
- NuGet packages
- Projects & solutions
- EF Core (incl. multi-project)
- User secrets
- Testing
- Day-to-day dev
- `dotnet watch run`

## Tools & templates
```bash
dotnet tool update --global --all          # update all global tools at once
dotnet tool list --global                  # list global tools
dotnet tool update --global <tool-name>    # update a specific tool
dotnet new list                            # list installed templates
dotnet new update                          # update all templates
dotnet new install <PackageName>           # install / reinstall a template
```

## Housekeeping & info
```bash
dotnet --info            # SDK + runtime info — first stop when debugging environment issues
dotnet --list-sdks       # installed SDKs
dotnet --list-runtimes   # installed runtimes
dotnet sdk check         # which SDKs/runtimes are out of date — run periodically
```

## Workloads
```bash
dotnet workload list     # installed workloads (MAUI, Android, iOS, WASM, ...)
dotnet workload update   # update all
dotnet workload repair   # fix broken workloads
```

## NuGet packages
```bash
dotnet add package <Name>                              # add
dotnet remove package <Name>                           # remove
dotnet list package --outdated                         # what needs updating
dotnet list package --vulnerable                       # security check
dotnet list package --vulnerable --include-transitive  # full audit incl. transitive deps
dotnet nuget locals all --clear                        # nuke NuGet caches when things go weird
```

## Projects & solutions
```bash
dotnet new sln                         # create a solution (use .slnx for the newer XML format)
dotnet sln add <project.csproj>        # add project to solution
dotnet add reference <project.csproj>  # project-to-project reference
dotnet restore                         # restore deps (usually automatic)
dotnet clean                           # clean build outputs
dotnet build                           # build project/solution
```

## EF Core
The DbContext usually lives in `*.Infrastructure` while the host is `*.Api`, so point the tool at
both. Run these from the solution root.
```bash
# Add a migration: --project = where the DbContext/migrations live, --startup-project = the host
dotnet ef migrations add <Name> --project src/CodeLab.HelloWorld.Infrastructure \
                                --startup-project src/CodeLab.HelloWorld.Api

dotnet ef database update      --project src/CodeLab.HelloWorld.Infrastructure \
                                --startup-project src/CodeLab.HelloWorld.Api

dotnet ef migrations remove    --project src/CodeLab.HelloWorld.Infrastructure \
                                --startup-project src/CodeLab.HelloWorld.Api

# Generate an idempotent SQL script for prod (review before applying — never auto-migrate prod blindly)
dotnet ef migrations script --idempotent --output migrate.sql \
                            --project src/CodeLab.HelloWorld.Infrastructure \
                            --startup-project src/CodeLab.HelloWorld.Api

# Reverse-engineer an existing PostgreSQL DB (Npgsql)
dotnet ef dbcontext scaffold "Host=localhost;Database=app;Username=postgres;Password=..." \
    Npgsql.EntityFrameworkCore.PostgreSQL --output-dir Models --use-database-names
```
> Tip: if `dotnet ef` is missing, install it once with `dotnet tool install --global dotnet-ef`.

## User secrets (local dev — never commit secrets)
```bash
dotnet user-secrets init                                   # add a UserSecretsId to the csproj
dotnet user-secrets set "Database:ConnectionString" "..."  # set a secret
dotnet user-secrets list                                   # list secrets for this project
```

## Testing
```bash
dotnet test                                          # run all tests
dotnet test --filter "FullyQualifiedName~Players"    # run a subset by name
dotnet test --collect:"XPlat Code Coverage"          # collect coverage
```

## Day-to-day dev
```bash
dotnet watch run           # hot reload on save — see below
dotnet format              # auto-format to match .editorconfig
dotnet run                 # run the project
dotnet publish -c Release  # publish for deployment
```

## `dotnet watch run`
Edit a `.cs` file and save: most edits (method bodies, new methods) hot-reload while the API keeps
running; structural changes (new types, DI config, csproj) trigger an automatic full restart.

```bash
dotnet watch run                    # default, with hot reload
dotnet watch run --no-hot-reload    # force full restarts (better for some debugging setups)
dotnet watch run --non-interactive  # auto-accept restart prompts (CI / containers)
```
While running: `Ctrl+R` forces a manual restart, `Ctrl+C` stops. For breakpoint debugging, prefer
the IDE's built-in hot reload (VS / Rider) over the CLI.
