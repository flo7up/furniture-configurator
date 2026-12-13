# Running the demo on Azure

One way to host the configurator: one container on Azure Container Apps (consumption plan, scales to zero)
that talks to Claude through Microsoft Foundry. Nothing needs to be installed on a laptop: the image is built
in Azure Container Registry and everything else is the Azure CLI.

Names in angle brackets are yours to choose: `<app>`, `<environment>`, `<resource-group>`, `<registry>`,
`<foundry-account>`. Keep real names, subscription ids, the access code and the owner key out of the
repository: they belong in your shell, in Container App secrets or in an `app.yaml` that stays local
(`.gitignore` already skips `app.yaml`).

## What runs where

| Piece | Azure resource | Notes |
|---|---|---|
| App (web UI + FastAPI) | Container App `<app>` in environment `<environment>` | 0.5 vCPU, 1 GiB, 0 to 1 replica; logs off (no Log Analytics) |
| Image | Container Registry (Basic) | built with `az acr build` |
| Ratings, criteria edits, spend ledger | Azure Files share mounted at `/data` | `FC_DATA_DIR=/data`, `FC_CRITERIA=/data/criteria.yaml` |
| Claude | Foundry (AIServices) account, deployment `claude-opus-5-5` (Hosted on Azure, Global Standard) | needs a pay-as-you-go subscription |
| Model access | User-assigned managed identity | `AcrPull` on the registry, `Cognitive Services User` on the Foundry account |

## App settings

| Variable | Value |
|---|---|
| `ANTHROPIC_FOUNDRY_RESOURCE` | the Foundry account name (`https://<foundry-account>.services.ai.azure.com`) |
| `AZURE_CLIENT_ID` | client id of the managed identity (so azure-identity picks it) |
| `FC_ACCESS_CODE` | secret: the code visitors enter; `https://<app>/?access=<code>` signs in with one click |
| `FC_ACCESS_SCOPE` | optional, `chat`: the designer is open to everyone and only the chat (Claude spend) and the Quality page need the code |
| `FC_ACCESS_HELP_URL` | optional: where visitors can ask for a code, for example the repository's issues page |
| `FC_VERIFY_META` | optional: site-ownership tags such as `shipscreener-verify=<token>`; set them with `az containerapp update --set-env-vars`, no rebuild needed |
| `FC_OWNER_KEY` | secret: unlocks owner actions on the Quality page |
| `FC_DAILY_BUDGET_USD` | for example `5`: chat pauses for the rest of the UTC day once estimated Claude spend reaches it |
| `FC_CHAT_PER_HOUR` | `30`: chat turns per visitor per hour |
| `FC_TRUST_PROXY` | `1`: take the visitor's address from the ingress proxy |

## Deploying a new version

```bash
az acr build -r <registry> -t furniture-configurator:<git-sha> .
az containerapp update -n <app> -g <resource-group> --image <registry>.azurecr.io/furniture-configurator:<git-sha>
```

## Setting it up from scratch

1. Foundry: create an `AIServices` account with a custom subdomain in a region that offers Claude (for
   example Sweden Central), then create the deployment with a PUT on
   `.../accounts/<foundry-account>/deployments/claude-opus-5-5` whose body sets `sku: {name: GlobalStandard, capacity: 40}`,
   `properties.model: {format: Anthropic, name: claude-opus-5-5, version: "2"}` and
   `properties.modelProviderData: {organizationName, countryCode, industry}`. Those three values accept
   Anthropic's Marketplace terms for the organization; use the real organization's details.
   They are sent to Azure in the request and do not belong in the repository.
2. Registry, storage account with a file share, and a Container Apps environment
   (`--logs-destination none`); register the share on the environment with `az containerapp env storage set`.
3. A user-assigned identity with the two roles above.
4. `az containerapp create --yaml app.yaml`: the YAML (keep it out of git) holds the identity, registry, secrets, the env
   variables above, the `/healthz` probes, `minReplicas: 0`, `maxReplicas: 1`, and the Azure Files volume
   with `mountOptions: dir_mode=0777,file_mode=0777,uid=1000,gid=1000,mfsymlinks,nobrl` (the container runs
   as uid 1000; `nobrl` lets SQLite lock files on the share).

Keep `maxReplicas` at 1: open chats live in the server's memory, and SQLite on a file share must not be
written by two replicas at once.

## Costs

- Container Apps: free while usage stays inside the monthly grant (180,000 vCPU-seconds, 360,000 GiB-seconds,
  2 million requests per subscription); the app costs nothing while scaled to zero.
- Container Registry Basic: about US$5 a month. Storage: a few cents.
- Claude: per token at Anthropic's list prices, billed through Azure Marketplace. A design turn (designer,
  reviewer and three specialists) costs about US$0.15 to 0.20; the daily cap bounds it.

The first request after a quiet period waits for the container to start (about 30 to 40 seconds).
