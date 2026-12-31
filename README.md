# aws-tag-all-resources

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) ![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white) ![AWS](https://img.shields.io/badge/AWS-232F3E?logo=amazonwebservices&logoColor=white)

A Lambda that walks every enabled region in your AWS account and applies one tag to the resources it can find. It does not reach every resource: see [Coverage](#coverage). Idempotent, so you can run it on a schedule without re-tagging anything that already carries the tag.

## Why this exists

The Resource Groups Tagging API [does not return resources that never had a tag](https://docs.aws.amazon.com/resourcegroupstagging/latest/APIReference/API_GetResources.html). AWS points to Resource Explorer with a `tag:none` query for those.

Many resources already carry a tag that AWS or a tool added (CloudFormation, Auto Scaling and others), so the Tagging API returns them. Some services are easy to leave with no tag at all. This Lambda lists four of them through their own APIs:

- WAFv2 (WebACLs, IPSets, RuleGroups, RegexPatternSets, in both `REGIONAL` and `CLOUDFRONT` scope)
- CloudFront distributions
- Route 53 hosted zones and health checks
- Global Accelerator accelerators (control plane only in `us-west-2`)

It joins that list with the Tagging API output, works on up to 8 regions in parallel, sends `TagResources` calls in batches of 20 ARNs, and retries throttled ARNs in five passes.

## Coverage

| Resource | Tagged? |
|---|---|
| Returned by `GetResources` (has a tag now, or had one before) | yes, except the excluded types |
| Never tagged: WAFv2, CloudFront distributions, Route 53 zones and health checks, Global Accelerator | yes |
| Never tagged, any other service (IAM included) | **no**, the Lambda does not see it |
| CloudFormation stacks, CloudWatch log groups, S3 objects, network interfaces and the other entries in `EXCLUDED_RESOURCE_TYPES` | no |

To see what is left without your tag, use Resource Explorer. `inspectResources.py` only reports what the Tagging API returns.

## What it does

1. Lists every region opted in for the account.
2. For each region, up to 8 in parallel, calls `resourcegroupstaggingapi:GetResources`, finds resources missing your tag, and applies it with `tag_resources` in batches of 20 (AWS hard limit).
3. Tags WAFv2, CloudFront, Route 53 zones and health checks, and Global Accelerator directly. The Tagging API does not return them when they never had a tag.
4. Retries throttled batches with five backoff passes (3 to 60 seconds). ELB `AddTags` is usually the throttle source.
5. Returns a per-region summary: scanned, tagged, failed, transient.

## What you need to set

Open `tagAllResources.py` and edit two lines near the top:

```python
TAG_KEY = "REPLACE_WITH_YOUR_TAG_KEY"
TAG_VALUE = "REPLACE_WITH_YOUR_TAG_VALUE"
```

The Lambda refuses to start if either still contains `REPLACE_WITH_`, so you cannot accidentally tag your whole account with placeholder strings.

Do the same edit in `inspectResources.py` if you want to run the local inspection helper.

Optional environment variable on the Lambda:

| Variable | Default | What it does |
|---|---|---|
| `DRY_RUN` | `false` | When `true`, logs what would be tagged but does not call `TagResources` |

## Deploy

```bash
./deploy.sh
```

The script reads your AWS account ID from `aws sts get-caller-identity`. Override the region with `AWS_REGION=eu-west-1 ./deploy.sh` if you want something other than the default `eu-central-1`.

**`deploy.sh` goes live at once:** it sets `DRY_RUN=false` and enables the schedule. To try first, change both `DRY_RUN=false` lines in the script to `DRY_RUN=true`.

It is idempotent: re-running updates the Lambda code, IAM policies, and the EventBridge Scheduler in place. Default schedule fires twice a day, at 00:00 and 12:00 Europe/Istanbul.

Smoke test after deploy:

```bash
aws lambda invoke \
    --function-name tagAllResources \
    --region eu-central-1 \
    --cli-binary-format raw-in-base64-out \
    --payload '{}' \
    /tmp/out.json && cat /tmp/out.json
```

Response shape:

```json
{
    "dry_run": false,
    "regions": 17,
    "total_tagged": 423,
    "total_failed": 2,
    "per_region": [
        {"region": "eu-west-1", "scanned_untagged": 120, "tagged": 120, "failed": 0}
    ]
}
```

## What it does not do

- **Never-tagged resources outside the four services above.** See Coverage.
- **CloudFormation stacks.** Tagging a stack starts a stack update, which can change resources. Tag stacks at creation time instead.
- **CloudWatch log groups.** Excluded by default. Edit `EXCLUDED_RESOURCE_TYPES` in `tagAllResources.py` if you want them in.
- **S3 objects.** Only buckets are tagged. Object-level tagging is a different scale of problem.

## Known sharp edges

- `TagResources` reports failures per ARN, but a request-level `InvalidParameterException` fails the whole batch of 20. The Lambda then retries each ARN on its own to find the one that caused it.
- ELB listener-rule tagging has a low rate limit. On accounts with hundreds of listener rules, the throttle retry loop does real work. Five backoff passes are configured (3s, 7s, 15s, 30s, 60s); raise them if you still see timeouts.
- Lambda timeout is 15 minutes. At ~30 enabled regions with tens of thousands of resources you can get close. If you do, lower `MAX_REGION_WORKERS` (less parallelism, more throttle headroom) or shard regions across multiple invocations.

## Files

| File | What it is |
|---|---|
| `tagAllResources.py` | Lambda handler |
| `inspectResources.py` | Local script: count untagged resources by service/type in one region |
| `lambdaRole.json` | Inline policy for the Lambda execution role |
| `trustPolicy.json` | Lambda service trust policy |
| `schedulerInvokePolicy.json` | Lets EventBridge Scheduler invoke this function |
| `schedulerTrustPolicy.json` | Scheduler trust policy template (`__ACCOUNT_ID__` rendered by `deploy.sh`) |
| `tests/` | Coverage test with a fake boto3 client (`pytest tests/`) |
| `deploy.sh` | Creates or updates IAM roles, the Lambda, and the schedule |

## License

MIT. See [LICENSE](LICENSE).

---

Part of my cloud-engineering portfolio → **[frkangungor.com](https://frkangungor.com)**
