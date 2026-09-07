from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

NOISE_DIRECTORIES = frozenset(
    {
        ".cache",
        ".git",
        ".hg",
        ".mypy_cache",
        ".next",
        ".nuxt",
        ".pytest_cache",
        ".ruff_cache",
        ".svn",
        "__pycache__",
        "bin",
        "build",
        "coverage",
        "dist",
        "node_modules",
        "obj",
        "out",
        "target",
        "vendor",
    }
)

BINARY_EXTENSIONS = frozenset(
    {
        ".7z",
        ".avi",
        ".bmp",
        ".class",
        ".dll",
        ".dylib",
        ".eot",
        ".exe",
        ".gif",
        ".gz",
        ".ico",
        ".jar",
        ".jpeg",
        ".jpg",
        ".lockb",
        ".mov",
        ".mp3",
        ".mp4",
        ".o",
        ".otf",
        ".pdf",
        ".png",
        ".pyc",
        ".so",
        ".tar",
        ".tgz",
        ".ttf",
        ".wav",
        ".webp",
        ".woff",
        ".woff2",
        ".zip",
    }
)

GENERATED_PATTERNS = ("*.min.js", "*.min.css", "*.map")


@dataclass(frozen=True)
class IgnoreRule:
    base_directory: str
    pattern: str
    negated: bool
    directory_only: bool
    anchored: bool

    def matches(self, path: str) -> bool:
        if self.base_directory:
            prefix = self.base_directory + "/"
            if not path.startswith(prefix):
                return False
            relative = path[len(prefix) :]
        else:
            relative = path

        if self.anchored or "/" in self.pattern:
            if fnmatchcase(relative, self.pattern):
                return True
            if self.directory_only:
                parents = _directory_prefixes(relative)
                return any(fnmatchcase(parent, self.pattern) for parent in parents)
            return False

        parts = relative.split("/")
        candidates = parts[:-1] if self.directory_only else parts
        return any(fnmatchcase(part, self.pattern) for part in candidates)


def parse_gitignore(content: str, *, base_directory: str) -> list[IgnoreRule]:
    rules: list[IgnoreRule] = []
    for raw_line in content.splitlines():
        line = raw_line.rstrip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("\\#") or line.startswith("\\!"):
            line = line[1:]
        negated = line.startswith("!")
        if negated:
            line = line[1:]
        directory_only = line.endswith("/")
        line = line.rstrip("/")
        anchored = line.startswith("/")
        line = line.lstrip("/")
        if not line:
            continue
        rules.append(
            IgnoreRule(
                base_directory=base_directory,
                pattern=line,
                negated=negated,
                directory_only=directory_only,
                anchored=anchored,
            )
        )
    return rules


def is_gitignored(path: str, rules: list[IgnoreRule]) -> bool:
    ignored = False
    for rule in rules:
        if rule.matches(path):
            ignored = not rule.negated
    return ignored


def is_noise_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    if any(part.casefold() in NOISE_DIRECTORIES for part in parts[:-1]):
        return True
    filename = parts[-1].casefold()
    return any(fnmatchcase(filename, pattern) for pattern in GENERATED_PATTERNS)


def has_known_binary_extension(path: str) -> bool:
    return PurePosixPath(path).suffix.casefold() in BINARY_EXTENSIONS


def looks_binary(content: bytes) -> bool:
    return b"\x00" in content


def _directory_prefixes(path: str) -> list[str]:
    parts = path.split("/")
    return ["/".join(parts[:index]) for index in range(1, len(parts))]
