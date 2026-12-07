# Starting a CI risk scan

The skill does not read `<+trigger.*>`. It only looks at the clone.

A pull-request clone sets `$DRONE_PULL_REQUEST`. The skill then submits
`CIRiskScan` and comments on the pull request. A branch clone leaves
`$DRONE_PULL_REQUEST` empty and stays a `CodeRepository` scan with no comment.

Both a webhook and a later pipeline execute call work when they clone the pull
request. They pass the same codebase inputs:

- `connectorRef`
- `repoName`, when the connector does not already name the repository
- `build.type`: `PR`
- `build.spec.number`: the pull request number

The webhook writes those as `inputYaml`, with `<+trigger.prNumber>` for the
number. An execute API call passes the same fields as literals. A pull request
number on its own is not enough, because `connectorRef` and `repoName` are also
runtime inputs. A branch build leaves `$DRONE_PULL_REQUEST` empty and correctly
stays on the code-scan path.

The LLM connector, model name, and MCP connector refs are stored on the
pipeline Agent step when the pipeline is created. They are not passed per run.

After the scan is submitted, the skill posts the phase 10 summary as a pull
request comment. It uses `DRONE_NETRC_USERNAME` and `DRONE_NETRC_PASSWORD`, and
the provider comes from the repository URL: GitHub, GitLab, Bitbucket, or Azure
Repos. A failed comment is logged and does not undo the scan. Code scans never
comment.
