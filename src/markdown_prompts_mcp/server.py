from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from base64 import b64encode
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP


DEFAULT_PROMPTS_ROOT = Path("/repo")
DEFAULT_MCP_HOST = "127.0.0.1"
DEFAULT_MCP_PORT = 8001
DEFAULT_MCP_TRANSPORT = "stdio"
DEFAULT_MCP_MOUNT_PATH = "/"
DEFAULT_STREAMABLE_HTTP_PATH = "/mcp"
DEFAULT_PROMPTS_GIT_CACHE_DIR = Path("/tmp/markdown-prompts-mcp/repo")
DEFAULT_PROMPTS_GIT_SYNC_SECONDS = 300
IGNORED_DIRS = {
    ".git",
    ".cache",
    ".claude",
    ".devcontainer",
    ".venv",
    "__pycache__",
    "build",
    "coverage",
    "dist",
    "node_modules",
    "target",
    "tmp",
    "vendor",
}
MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdx", ".mdown", ".MD", ".MDT"}
_PROMPTS_ROOT_LOCK = threading.Lock()
_PROMPTS_ROOT_CACHE: Path | None = None
_PROMPTS_ROOT_CACHE_AT = 0.0


@dataclass(frozen=True)
class PromptDoc:
    path: Path
    root: Path
    text: str
    lines: list[str]
    title: str
    headings: tuple[str, ...]

    @property
    def relative_path(self) -> str:
        try:
            return str(self.path.relative_to(self.root))
        except ValueError:
            return str(self.path)


def _prompts_root() -> Path:
    git_url = _prompts_git_url()
    if git_url:
        return _git_prompts_root(git_url)
    value = os.getenv("PROMPTS_ROOT", "").strip()
    if value:
        root = Path(value).expanduser()
    elif DEFAULT_PROMPTS_ROOT.exists():
        root = DEFAULT_PROMPTS_ROOT
    else:
        root = Path.cwd()
    return root.resolve()


def _prompts_git_url() -> str:
    return os.getenv("PROMPTS_GIT_URL", "").strip()


def _prompts_git_ref() -> str:
    return os.getenv("PROMPTS_GIT_REF", "").strip()


def _prompts_git_subdir() -> str:
    return os.getenv("PROMPTS_GIT_SUBDIR", "").strip().strip("/")


def _prompts_git_cache_dir() -> Path:
    value = os.getenv("PROMPTS_GIT_CACHE_DIR", "").strip()
    path = Path(value).expanduser() if value else DEFAULT_PROMPTS_GIT_CACHE_DIR
    return path.resolve()


def _prompts_git_sync_seconds() -> int:
    value = os.getenv("PROMPTS_GIT_SYNC_SECONDS", "").strip()
    if not value:
        return DEFAULT_PROMPTS_GIT_SYNC_SECONDS
    try:
        seconds = int(value)
    except ValueError as exc:
        raise ValueError(f"Invalid PROMPTS_GIT_SYNC_SECONDS value: {value!r}") from exc
    return max(0, seconds)


def _prompts_git_http_header() -> str:
    return os.getenv("PROMPTS_GIT_HTTP_HEADER", "").strip()


def _prompts_gitlab_token() -> str:
    return os.getenv("PROMPTS_GITLAB_TOKEN", "").strip()


def _prompts_gitlab_token_type() -> str:
    value = os.getenv("PROMPTS_GITLAB_TOKEN_TYPE", "").strip().lower()
    return value or "private-token"


def _prompts_gitlab_auth_mode() -> str:
    value = os.getenv("PROMPTS_GITLAB_AUTH_MODE", "").strip().lower()
    return value or "header"


def _prompts_gitlab_username() -> str:
    value = os.getenv("PROMPTS_GITLAB_USERNAME", "").strip()
    if value:
        return value
    return "gitlab-ci-token" if _prompts_gitlab_token_type() == "job-token" else "oauth2"


def _git_extra_headers() -> list[str]:
    headers: list[str] = []
    gitlab_token = _prompts_gitlab_token()
    if gitlab_token:
        token_type = _prompts_gitlab_token_type()
        auth_mode = _prompts_gitlab_auth_mode()
        header_names = {
            "private-token": "PRIVATE-TOKEN",
            "job-token": "JOB-TOKEN",
        }
        try:
            header_name = header_names[token_type]
        except KeyError as exc:
            supported = ", ".join(sorted(header_names))
            raise ValueError(
                f"Unsupported PROMPTS_GITLAB_TOKEN_TYPE value: {token_type!r}. Supported values: {supported}"
            ) from exc

        if auth_mode == "header":
            headers.append(f"{header_name}: {gitlab_token}")
        elif auth_mode == "basic":
            credentials = f"{_prompts_gitlab_username()}:{gitlab_token}".encode("utf-8")
            headers.append(f"Authorization: Basic {b64encode(credentials).decode('ascii')}")
        else:
            raise ValueError(
                "Unsupported PROMPTS_GITLAB_AUTH_MODE value: "
                f"{auth_mode!r}. Supported values: basic, header"
            )

    extra_header = _prompts_git_http_header()
    if extra_header:
        headers.append(extra_header)
    return headers


def _git_prompts_root(git_url: str) -> Path:
    global _PROMPTS_ROOT_CACHE, _PROMPTS_ROOT_CACHE_AT

    sync_seconds = _prompts_git_sync_seconds()
    with _PROMPTS_ROOT_LOCK:
        now = time.monotonic()
        if (
            _PROMPTS_ROOT_CACHE is not None
            and _PROMPTS_ROOT_CACHE.exists()
            and now - _PROMPTS_ROOT_CACHE_AT < sync_seconds
        ):
            return _PROMPTS_ROOT_CACHE

        root = _sync_git_repo(git_url)
        _PROMPTS_ROOT_CACHE = root
        _PROMPTS_ROOT_CACHE_AT = now
        return root


def _git_command(*args: str) -> list[str]:
    command = ["git"]
    for header in _git_extra_headers():
        command.extend(["-c", f"http.extraHeader={header}"])
    command.extend(args)
    return command


def _run_git(*args: str, cwd: Path | None = None) -> None:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    subprocess.run(
        _git_command(*args),
        cwd=str(cwd) if cwd is not None else None,
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _sync_git_repo(git_url: str) -> Path:
    cache_dir = _prompts_git_cache_dir()
    ref = _prompts_git_ref()
    subdir = _prompts_git_subdir()

    cache_dir.parent.mkdir(parents=True, exist_ok=True)
    git_dir = cache_dir / ".git"
    if git_dir.exists():
        _run_git("remote", "set-url", "origin", git_url, cwd=cache_dir)
        if ref:
            _run_git("fetch", "--depth", "1", "origin", ref, cwd=cache_dir)
            _run_git("checkout", "--force", "FETCH_HEAD", cwd=cache_dir)
        else:
            _run_git("pull", "--ff-only", "--depth", "1", cwd=cache_dir)
    else:
        if cache_dir.exists():
            shutil.rmtree(cache_dir)
        clone_args = ["clone", "--depth", "1"]
        if ref:
            clone_args.extend(["--branch", ref])
        clone_args.extend([git_url, str(cache_dir)])
        _run_git(*clone_args)

    root = cache_dir / subdir if subdir else cache_dir
    resolved = root.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Configured prompts path does not exist in git repo: {resolved}")
    if not resolved.is_dir():
        raise NotADirectoryError(f"Configured prompts path is not a directory: {resolved}")
    return resolved


def _mcp_host() -> str:
    return os.getenv("MCP_HOST", DEFAULT_MCP_HOST).strip() or DEFAULT_MCP_HOST


def _mcp_port() -> int:
    value = os.getenv("MCP_PORT", "").strip()
    if not value:
        return DEFAULT_MCP_PORT
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"Invalid MCP_PORT value: {value!r}") from exc


def _mcp_transport() -> str:
    value = os.getenv("MCP_TRANSPORT", "").strip()
    transport = (value or DEFAULT_MCP_TRANSPORT).lower()
    aliases = {
        "stdio": "stdio",
        "sse": "sse",
        "http": "streamable-http",
        "streamable-http": "streamable-http",
        "streamable_http": "streamable-http",
        "streamablehttp": "streamable-http",
    }
    try:
        return aliases[transport]
    except KeyError as exc:
        supported = ", ".join(sorted(aliases))
        raise ValueError(
            f"Unsupported MCP_TRANSPORT value: {value!r}. Supported values: {supported}"
        ) from exc


def _mcp_mount_path() -> str:
    return os.getenv("MCP_MOUNT_PATH", DEFAULT_MCP_MOUNT_PATH).strip() or DEFAULT_MCP_MOUNT_PATH


def _streamable_http_path() -> str:
    return os.getenv("MCP_STREAMABLE_HTTP_PATH", DEFAULT_STREAMABLE_HTTP_PATH).strip() or DEFAULT_STREAMABLE_HTTP_PATH


def _is_markdown(path: Path) -> bool:
    return path.suffix in MARKDOWN_SUFFIXES


def _walk_markdown_files(root: Path) -> list[Path]:
    matches: list[Path] = []
    for current_root, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and not d.startswith(".")]
        for filename in files:
            path = Path(current_root) / filename
            if _is_markdown(path):
                matches.append(path)
    return matches


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _extract_title(lines: list[str], fallback: str) -> str:
    for line in lines[:50]:
        match = re.match(r"^#\s+(.+?)\s*$", line)
        if match:
            return match.group(1).strip()
    return fallback


def _extract_headings(lines: list[str]) -> tuple[str, ...]:
    headings: list[str] = []
    for line in lines:
        match = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
        if match:
            headings.append(match.group(1).strip())
    return tuple(headings)


def _build_index(root: Path) -> list[PromptDoc]:
    if not root.exists():
        return []
    docs: list[PromptDoc] = []
    for path in _walk_markdown_files(root):
        try:
            text = _read_text(path)
        except OSError:
            continue
        lines = text.splitlines()
        if not lines and not text.strip():
            continue
        docs.append(
            PromptDoc(
                path=path,
                root=root,
                text=text,
                lines=lines,
                title=_extract_title(lines, path.stem),
                headings=_extract_headings(lines),
            )
        )
    return docs


def _indexed_docs() -> tuple[PromptDoc, ...]:
    return tuple(_build_index(_prompts_root()))


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _query_terms(query: str) -> list[str]:
    return [term for term in _normalize(query).split() if term]


def _snippets(lines: list[str], terms: list[str], radius: int = 2, limit: int = 4) -> list[dict[str, Any]]:
    snippets: list[dict[str, Any]] = []
    seen: set[int] = set()
    lowered_terms = [term.lower() for term in terms]
    for idx, line in enumerate(lines):
        hay = line.lower()
        if not any(term in hay for term in lowered_terms):
            continue
        start = max(0, idx - radius)
        end = min(len(lines), idx + radius + 1)
        if start in seen:
            continue
        seen.add(start)
        snippets.append(
            {
                "start_line": start + 1,
                "end_line": end,
                "text": "\n".join(lines[start:end]).rstrip(),
            }
        )
        if len(snippets) >= limit:
            break
    return snippets


def _score_doc(doc: PromptDoc, terms: list[str]) -> int:
    haystack = "\n".join([doc.path.name, doc.relative_path, doc.title, " ".join(doc.headings), doc.text]).lower()
    score = 0
    for term in terms:
        if term in doc.path.name.lower():
            score += 30
        if term in doc.title.lower():
            score += 20
        if any(term in heading.lower() for heading in doc.headings):
            score += 15
        if term in haystack:
            score += 5
    if terms and all(term in haystack for term in terms):
        score += 20
    return score


def _search(query: str, limit: int = 10) -> list[dict[str, Any]]:
    terms = _query_terms(query)
    ranked = sorted(
        (
            {
                "path": str(doc.path),
                "relative_path": doc.relative_path,
                "title": doc.title,
                "headings": list(doc.headings[:20]),
                "score": _score_doc(doc, terms),
                "snippets": _snippets(doc.lines, terms),
            }
            for doc in _indexed_docs()
        ),
        key=lambda item: item["score"],
        reverse=True,
    )
    filtered = [item for item in ranked if item["score"] > 0]
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in filtered:
        if item["path"] in seen:
            continue
        seen.add(item["path"])
        deduped.append(item)
        if len(deduped) >= limit:
            break
    return deduped


def _resolve_prompt_path(path: str) -> Path:
    root = _prompts_root()
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Path must stay within prompts root: {root}") from exc
    return resolved


def _read_doc(path: Path, section: str | None = None) -> dict[str, Any]:
    text = _read_text(path)
    lines = text.splitlines()
    if section:
        section_lower = section.lower()
        for idx, line in enumerate(lines):
            if section_lower in line.lower():
                start = max(0, idx - 3)
                end = min(len(lines), idx + 8)
                return {
                    "path": str(path),
                    "section": section,
                    "start_line": start + 1,
                    "end_line": end,
                    "text": "\n".join(lines[start:end]).rstrip(),
                }
    return {
        "path": str(path),
        "text": text,
    }


mcp = FastMCP(
    "markdown-prompts-mcp",
    host=_mcp_host(),
    port=_mcp_port(),
    mount_path=_mcp_mount_path(),
    streamable_http_path=_streamable_http_path(),
)


@mcp.tool()
def server_info() -> dict[str, Any]:
    """Return the configured prompts root and prompt count."""
    root = _prompts_root()
    docs = list(_indexed_docs())
    git_url = _prompts_git_url()
    return {
        "prompts_root": str(root),
        "source": "git" if git_url else "filesystem",
        "git_url": git_url or None,
        "git_ref": _prompts_git_ref() or None,
        "git_subdir": _prompts_git_subdir() or None,
        "gitlab_token_configured": bool(_prompts_gitlab_token()),
        "gitlab_token_type": _prompts_gitlab_token_type() if _prompts_gitlab_token() else None,
        "gitlab_auth_mode": _prompts_gitlab_auth_mode() if _prompts_gitlab_token() else None,
        "exists": root.exists(),
        "count": len(docs),
    }


@mcp.tool()
def list_prompts(limit: int = 50) -> dict[str, Any]:
    """List markdown prompt files in the configured repo."""
    docs = sorted(_indexed_docs(), key=lambda doc: doc.relative_path.lower())
    root = _prompts_root()
    return {
        "prompts_root": str(root),
        "exists": root.exists(),
        "count": len(docs),
        "documents": [
            {
                "path": str(doc.path),
                "relative_path": doc.relative_path,
                "title": doc.title,
                "headings": list(doc.headings[:20]),
            }
            for doc in docs[:limit]
        ],
    }


@mcp.tool()
def search_prompts(query: str, limit: int = 10) -> dict[str, Any]:
    """Search prompt files by name, headings, and content."""
    return {
        "query": query,
        "results": _search(query, limit=limit),
    }


@mcp.tool()
def read_prompt(path: str, section: str | None = None) -> dict[str, Any]:
    """Read a prompt file or a matching section inside it."""
    file_path = _resolve_prompt_path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Prompt file not found: {file_path}")
    return _read_doc(file_path, section=section)


def main() -> None:
    transport = _mcp_transport()
    if transport == "streamable-http":
        print(
            f"markdown-prompts-mcp listening on http://{_mcp_host()}:{_mcp_port()}{_streamable_http_path()} "
            f"(prompts root: {_prompts_root()})",
            file=sys.stderr,
            flush=True,
        )
    else:
        print(
            f"markdown-prompts-mcp starting with {transport} transport "
            f"(prompts root: {_prompts_root()})",
            file=sys.stderr,
            flush=True,
        )
    mcp.run(transport=transport)
