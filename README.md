# Markdown Prompts MCP Server

This server exposes a directory of markdown documents over MCP.

It can be used against a shared prompts repo, or any local repo that contains markdown files.

Typical use cases:

- shared prompt libraries
- project documentation repos
- internal playbooks and runbooks

What it does:

- lists markdown files under a configured root
- searches files by name, headings, and content
- reads a full file or a matching section

## Configuration

Environment variables:

- `PROMPTS_ROOT`: root folder to scan
  - if set, that path is used
  - if unset and `/repo` exists, `/repo` is used
  - otherwise the current working directory is used
- `PROMPTS_GIT_URL`: optional Git repository URL to clone and scan
  - when set, this takes precedence over `PROMPTS_ROOT`
  - works well for GitLab repos over HTTPS or SSH
- `PROMPTS_GIT_REF`: optional branch or tag to checkout
- `PROMPTS_GIT_SUBDIR`: optional subdirectory inside the cloned repo to scan
- `PROMPTS_GIT_CACHE_DIR`: local checkout path inside the container, defaults to `/tmp/markdown-prompts-mcp/repo`
- `PROMPTS_GIT_SYNC_SECONDS`: how often to refresh the checkout, defaults to `300`
- `PROMPTS_GIT_HTTP_HEADER`: optional extra HTTP header passed to `git` as `http.extraHeader`
  - useful for private HTTPS remotes when the container needs a token
- `PROMPTS_GITLAB_TOKEN`: GitLab token used for private repositories over HTTPS
- `PROMPTS_GITLAB_TOKEN_TYPE`: GitLab token header type, defaults to `private-token`
  - supported values: `private-token`, `job-token`
- `PROMPTS_GITLAB_AUTH_MODE`: how to send the GitLab token, defaults to `header`
  - supported values: `header`, `basic`
- `PROMPTS_GITLAB_USERNAME`: username for `basic` auth mode
  - defaults to `oauth2` for `private-token`
  - defaults to `gitlab-ci-token` for `job-token`
- `MCP_HOST`: bind address, defaults to `127.0.0.1`
- `MCP_PORT`: HTTP port, defaults to `8001`
- `MCP_TRANSPORT`: `stdio`, `sse`, or `streamable-http`
  - common aliases `http`, `streamable_http`, and `streamablehttp` are accepted and normalized to `streamable-http`
- `MCP_MOUNT_PATH`: mount path for HTTP transports, defaults to `/`
- `MCP_STREAMABLE_HTTP_PATH`: HTTP path for MCP, defaults to `/mcp`

## Local run

Create a virtualenv and install the package:

```bash
cd markdown-prompts-mcp
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Run it over `stdio`:

```bash
cd markdown-prompts-mcp
source .venv/bin/activate
export PROMPTS_ROOT=/path/to/markdown-repo
export MCP_TRANSPORT=stdio
python -m markdown_prompts_mcp
```

Run it from a Git repo:

```bash
cd markdown-prompts-mcp
source .venv/bin/activate
export PROMPTS_GIT_URL=https://gitlab.example.com/group/prompts.git
export PROMPTS_GIT_REF=master
export PROMPTS_GIT_SUBDIR=
export MCP_TRANSPORT=stdio
python -m markdown_prompts_mcp
```

Or use the checked-in entrypoint:

```bash
cd markdown-prompts-mcp
PROMPTS_ROOT=/path/to/markdown-repo MCP_TRANSPORT=stdio .venv/bin/python run_server.py
```

## Codex configuration

To register this server in Codex, add it to `~/.codex/config.toml`:

```toml
[mcp_servers.markdown-prompts-mcp]
command = "/absolute/path/to/markdown-prompts-mcp/.venv/bin/python"
args = ["/absolute/path/to/markdown-prompts-mcp/run_server.py"]

[mcp_servers.markdown-prompts-mcp.env]
PROMPTS_ROOT = "/absolute/path/to/markdown-repo"
MCP_TRANSPORT = "stdio"
```

After updating the config, restart Codex so the MCP server is relaunched.

### Codex case 2: stdio + GitLab repo

For the tested GitLab-backed `stdio` setup, use:

```toml
[mcp_servers.markdown-prompts-mcp]
command = "/absolute/path/to/markdown-prompts-mcp/.venv/bin/python"
args = ["/absolute/path/to/markdown-prompts-mcp/run_server.py"]

[mcp_servers.markdown-prompts-mcp.env]
MCP_TRANSPORT = "stdio"

PROMPTS_GIT_URL = "https://gitlab.example.com/group/prompts.git"
PROMPTS_GIT_REF = "master"
PROMPTS_GIT_SUBDIR = ""

PROMPTS_GITLAB_TOKEN = "YOUR_GITLAB_TOKEN"
PROMPTS_GITLAB_TOKEN_TYPE = "private-token"
PROMPTS_GITLAB_AUTH_MODE = "basic"
PROMPTS_GITLAB_USERNAME = "oauth2"

PROMPTS_GIT_CACHE_DIR = "/tmp/markdown-prompts-mcp-codex"
PROMPTS_GIT_SYNC_SECONDS = "0"
```

Notes:

- use `PROMPTS_GIT_SUBDIR = ""` when markdown files live at repo root
- for GitLab PATs over HTTPS, the tested config uses `basic` auth mode with `oauth2`
- if you do not want the token in `config.toml`, export `PROMPTS_GITLAB_TOKEN` in your shell before starting Codex and omit it from the file

## Claude configuration

This server also works with Claude clients over MCP.

### Claude Code

Anthropic documents adding local `stdio` MCP servers with `claude mcp add`. For this repo, run:

```bash
claude mcp add markdown-prompts-mcp \
  --env MCP_TRANSPORT=stdio \
  --env PROMPTS_GIT_URL=https://gitlab.example.com/group/prompts.git \
  --env PROMPTS_GIT_REF=master \
  --env PROMPTS_GIT_SUBDIR= \
  --env PROMPTS_GITLAB_TOKEN=YOUR_GITLAB_TOKEN \
  --env PROMPTS_GITLAB_TOKEN_TYPE=private-token \
  --env PROMPTS_GITLAB_AUTH_MODE=basic \
  --env PROMPTS_GITLAB_USERNAME=oauth2 \
  --env PROMPTS_GIT_CACHE_DIR=/tmp/markdown-prompts-mcp-claude \
  --env PROMPTS_GIT_SYNC_SECONDS=0 \
  -- /absolute/path/to/markdown-prompts-mcp/.venv/bin/python \
  /absolute/path/to/markdown-prompts-mcp/run_server.py
```

After that, verify it with:

```bash
claude mcp list
claude mcp get markdown-prompts-mcp
```

### Claude Desktop

For Claude Desktop, add this server to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "markdown-prompts-mcp": {
      "command": "/absolute/path/to/markdown-prompts-mcp/.venv/bin/python",
      "args": [
        "/absolute/path/to/markdown-prompts-mcp/run_server.py"
      ],
      "env": {
        "MCP_TRANSPORT": "stdio",
        "PROMPTS_GIT_URL": "https://gitlab.example.com/group/prompts.git",
        "PROMPTS_GIT_REF": "master",
        "PROMPTS_GIT_SUBDIR": "",
        "PROMPTS_GITLAB_TOKEN": "YOUR_GITLAB_TOKEN",
        "PROMPTS_GITLAB_TOKEN_TYPE": "private-token",
        "PROMPTS_GITLAB_AUTH_MODE": "basic",
        "PROMPTS_GITLAB_USERNAME": "oauth2",
        "PROMPTS_GIT_CACHE_DIR": "/tmp/markdown-prompts-mcp-claude",
        "PROMPTS_GIT_SYNC_SECONDS": "0"
      }
    }
  }
}
```

## Docker run

To start from the checked-in env template:

```bash
cd markdown-prompts-mcp
cp .env.example .env
```

Then edit `.env` and set at least:

- `PROMPTS_GIT_URL`
- `PROMPTS_GIT_REF`
- `PROMPTS_GITLAB_TOKEN`

If your markdown files live at the repository root, keep:

```bash
PROMPTS_GIT_SUBDIR=
```

If you want to serve it over HTTP from a container:

```bash
cd markdown-prompts-mcp
docker build -t markdown-prompts-mcp .
docker run --rm -p 8001:8001 \
  -e PROMPTS_ROOT=/repo \
  -e MCP_HOST=0.0.0.0 \
  -e MCP_PORT=8001 \
  -e MCP_TRANSPORT=streamable-http \
  -v /absolute/path/to/markdown-repo:/repo:ro \
  markdown-prompts-mcp
```

You can also run the container directly from `.env`:

```bash
cd markdown-prompts-mcp
docker build -t markdown-prompts-mcp .
docker run --rm -d \
  --name markdown-prompts-mcp \
  --env-file .env \
  -p 8001:8001 \
  markdown-prompts-mcp
```

Verify it:

```bash
docker ps --filter name=markdown-prompts-mcp
docker logs markdown-prompts-mcp
```

Or point the container directly at a GitLab repo instead of mounting a local directory:

```bash
cd markdown-prompts-mcp
docker build -t markdown-prompts-mcp .
docker run --rm -p 8001:8001 \
  -e PROMPTS_GIT_URL=https://gitlab.example.com/group/prompts.git \
  -e PROMPTS_GIT_REF=master \
  -e PROMPTS_GIT_SUBDIR= \
  -e PROMPTS_GITLAB_TOKEN=glpat-xxxxxxxxxxxxxxxxxxxx \
  -e PROMPTS_GITLAB_AUTH_MODE=header \
  -e MCP_HOST=0.0.0.0 \
  -e MCP_PORT=8001 \
  -e MCP_TRANSPORT=streamable-http \
  markdown-prompts-mcp
```

For private repos, either:

- use an SSH Git URL and provide SSH access in the container, or
- use HTTPS and set `PROMPTS_GITLAB_TOKEN`
- or use `PROMPTS_GIT_HTTP_HEADER` if you need a non-GitLab or custom header-based auth flow

GitLab token examples:

```bash
# Personal, project, or group access token via header
-e PROMPTS_GITLAB_TOKEN=glpat-xxxxxxxxxxxxxxxxxxxx

# Personal, project, or group access token via HTTP Basic auth
-e PROMPTS_GITLAB_TOKEN=glpat-xxxxxxxxxxxxxxxxxxxx \
-e PROMPTS_GITLAB_AUTH_MODE=basic \
-e PROMPTS_GITLAB_USERNAME=oauth2

# CI job token
-e PROMPTS_GITLAB_TOKEN=xxxxxxxxxxxxxxxxxxxx \
-e PROMPTS_GITLAB_TOKEN_TYPE=job-token

# CI job token via HTTP Basic auth
-e PROMPTS_GITLAB_TOKEN=xxxxxxxxxxxxxxxxxxxx \
-e PROMPTS_GITLAB_TOKEN_TYPE=job-token \
-e PROMPTS_GITLAB_AUTH_MODE=basic \
-e PROMPTS_GITLAB_USERNAME=gitlab-ci-token
```

The MCP endpoint is:

- `http://localhost:8001/mcp`

This is an MCP endpoint, not a generic REST API.

- `GET /` returns `404`
- plain `GET /mcp` usually returns `406 Not Acceptable`
- this is expected unless the client speaks MCP over Streamable HTTP

## MCP tools

- `server_info`
- `list_prompts`
- `search_prompts`
- `read_prompt`

The `server_info` tool also reports whether the source is `filesystem` or `git`, whether a GitLab token is configured, and which GitLab auth mode is active.

## Verifying HTTP transport

If the container is healthy, its logs should include a line like:

```text
markdown-prompts-mcp listening on http://0.0.0.0:8001/mcp
```

Quick checks:

```bash
docker logs markdown-prompts-mcp
curl -i http://localhost:8001/mcp
```

Expected results:

- `curl http://localhost:8001/mcp` without the SSE `Accept` header returns `406`
- this `406` response is normal and proves the HTTP MCP endpoint is reachable
- `GET /mcp` is not a browser-friendly health endpoint; a real MCP client must speak MCP

For a real client test, use an MCP client configured for Streamable HTTP against:

```text
http://localhost:8001/mcp
```
