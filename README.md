# Crop Sown Registry Dashboard API

The **dashboard service** of the OpenG2P crop sown registry: a read-only HTTP service that serves
aggregate statistics about the registry to the OAN dashboards. It exposes one endpoint per dashboard
chart and computes each response from the registry's materialized reporting views
(`cs_rpt_crop_sown`, `cs_rpt_sowing`, `cs_rpt_planning`, `cs_rpt_cultivation`, `cs_rpt_harvest`).

Each registry (farmer, livestock, crop sown, …) publishes its statistics through its own dashboard
service, and all of them share one HTTP contract. This service is the only component that holds
credentials for the crop sown registry database: the dashboards call the service and never the
database.

- **Stack:** Python 3.11, FastAPI, asyncpg, gunicorn with Uvicorn workers
- **Consumer:** the OAN dashboards backend-for-frontend (BFF), which caches responses
- **Data:** aggregates only. The service never returns names, identifiers, contact details, GPS
  points or coordinates

## Quick start

The reporting views are created by the crop sown registry itself (its db-seed image ships
`reporting_views.sql`; its Helm chart and local compose stack apply it). Against a local registry
stack:

```bash
# in the cropsown-registry repository: build the cs_rpt_* views
docker compose --env-file local/.env --profile reporting up reporting-views

# here
cp .env.example .env              # point DATABASE_URL at the crop sown registry database
docker compose up -d --build      # serves on http://localhost:8007
curl http://localhost:8007/health
curl "http://localhost:8007/api/v1/charts/cropKpis?region=ET04"
```

Interactive OpenAPI docs are served at `http://localhost:8007/docs`.

A Postman collection with every endpoint is in `postman/`. Each request has contract tests, and the
filters are included but disabled. Import it and set the `baseUrl` variable to the service's address
(default `http://localhost:8007`), or run it from the command line:

```bash
npx newman run "postman/Crop Sown Registry Dashboard Service.postman_collection.json" \
  --env-var baseUrl=http://localhost:8007
```

## Endpoints at a glance

| Endpoint | Returns |
| --- | --- |
| `GET /health` | Liveness and database connectivity |
| `GET /api/v1/charts/cropKpis` | Headline totals: area sown, owned area, farmers, registrations, crops, woredas, average plot |
| `GET /api/v1/charts/cropAreaByCrop` | Hectares and farmers per crop |
| `GET /api/v1/charts/cropAreaByRegion` | Hectares and farmers per region |
| `GET /api/v1/charts/cropAreaByZone`, `…ByWoreda`, `…ByKebele` | The same per zone, woreda and kebele, for map drill-down |
| `GET /api/v1/charts/cropTopWoredas` | The eight woredas with the most area sown |
| `GET /api/v1/charts/cropLandTenureSplit` | Plots and hectares per ownership type |
| `GET /api/v1/charts/cropBySeason` | Hectares and farmers per sowing season |
| `GET /api/v1/charts/cropTrendByMonth` | Farmers, area and owned area per sowing month |
| `GET /api/v1/charts/cropPlannedVsActual` | Hectares planned, sown, cultivated and harvested per crop; `…ByYear`, `…ByRegion`, `…ByZone`, `…ByWoreda`, `…ByKebele` give the same per crop year and per unit |
| `GET /api/v1/charts/cropProductivity` | Quintals harvested per hectare per crop |
| `GET /api/v1/charts/cropForecast` | Forecast production against quantity harvested so far, per crop |
| `GET /api/v1/charts/cropByStatus` | Registrations per approval-workflow status |
| `GET /api/v1/charts/cropByLifecycleStage` | Registrations per lifecycle stage |
| `GET /api/v1/charts/cropByRecordState` | Registrations per record status |

All chart endpoints accept the same filters: `region`, `zone`, `woreda`, `kebele`, `recordState`,
`status`, `season`, `cropYear` and `commodity`. See the [API reference](docs/api-reference.md) for
the full contract.

## Documentation

| Document | Contents |
| --- | --- |
| [Architecture](docs/architecture.md) | Where the service sits, data flow, data sources, design decisions |
| [API reference](docs/api-reference.md) | Every endpoint, parameter and response field, with examples |
| [Configuration](docs/configuration.md) | Environment variables |
| [Development](docs/development.md) | Local setup, tests, linting, adding an endpoint |
| [Deployment and operations](docs/deployment.md) | Container image, Helm, sizing, health checks, troubleshooting |
| [Security](docs/security.md) | Threat model, SQL-injection controls, network exposure, data protection |
| [AGENTS.md](AGENTS.md) | Rules for contributors and coding agents working in this repository |

## License

See [LICENSE](LICENSE).

## Continuous validation

See [ci/README.md](ci/README.md) for isolated PostgreSQL contract/auth tests,
GitHub checks and the validation-only Jenkins entry. Image publication and
deployment remain owned by the Crop Sown registry.

## Branches, environments and promotion

| Branch | Purpose | Deploys to |
| --- | --- | --- |
| `develop` | Integration branch. Every change is a pull request into `develop`. | New Dev |
| `staging` | What runs on staging. Changes only through a promotion pull request. | staging |
| `main` | Released code; release tags are cut here. Only code staging ran (checked). | prod (ATI), by digest, through cropsown-regsitry's gated operator job |

1. Branch from `develop` (`feat/...`, `fix/...`, `ci/...`, `docs/...`) and open the pull request against `develop`. Merge once the checks are green and the change is reviewed.
2. The merge builds and delivers to New Dev automatically.
3. **Promotion:** a maintainer opens one pull request `develop` → `staging` and merges it with a merge commit (no squash or rebase, so `staging` keeps the commits New Dev ran). The push to `staging` builds and delivers to staging. Staging builds are started only by that push, never by a branch scan.
4. Never commit to `staging` directly. A fix goes into `develop` first and is promoted.
5. Release: pull request `staging` → `main` after staging sign-off, merged with a merge commit, then tag. CI refuses a pull request into `main` from any branch but `staging`, and a `main` whose tree is not the tree of a `staging` commit (`ci/check_promotion.sh`).

Requested protection for `develop` and `staging` (set by an organisation admin): pull request required, checks green, no force push, no deletion. The default branch should be `develop`.

**This repository**

- Jenkins job: OAN Registries & Dashboard » cropsown-registry-dashboard-api (checks only)
- `develop`: checks; the cropsown-regsitry develop build packages the image and deploys it to New Dev
- `staging`: checks; staging runs the image of the cropsown-regsitry build that is promoted. Promote this repository together with cropsown-regsitry so `staging` here is the commit staging runs
- `main`: checks plus the production gate (main holds only code staging ran; `reports/release.json` archived). Prod does not rebuild: cropsown-regsitry's operator action `dashboard-api-promote-main` copies the digest staging runs to `eoan/cropsown-registry/dashboard-api:main-<commit12>`, and `prod-deploy` delivers and verifies it (cropsown-regsitry `docs/operations/dashboard-production.md`)
- Versions: built by the owning registry pipeline as `dashboard-api` / `dashboard-ui` with the registry's version (`<version>-develop.<build>`)
