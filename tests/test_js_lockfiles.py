import json

from devvantage import lockfiles

PACKAGE_LOCK = json.dumps({
    "lockfileVersion": 3,
    "packages": {
        "": {"name": "web"},
        "node_modules/react": {"version": "18.2.0"},
        "node_modules/@babel/core": {"version": "7.24.0"},
        "node_modules/old/node_modules/react": {"version": "16.14.0"},
        "node_modules/ui": {"resolved": "packages/ui", "link": True},
    },
})

YARN_V1 = '''# yarn lockfile v1

"@babel/core@^7.0.0", "@babel/core@^7.24.0":
  version "7.24.0"

debug@^2.6.9:
  version "2.6.9"

debug@^4.1.0:
  version "4.3.4"
'''

YARN_BERRY = '''__metadata:
  version: 8

"debug@npm:^4.1.0":
  version: 4.3.4
  resolution: "debug@npm:4.3.4"

"web@workspace:.":
  version: 0.0.0-use.local
'''

PNPM_V9 = '''lockfileVersion: '9.0'
importers:
  .:
    dependencies:
      react-dom:
        specifier: ^18.2.0
        version: 18.2.0(react@18.2.0)
      ui:
        specifier: workspace:*
        version: link:packages/ui
    devDependencies:
      '@babel/core':
        specifier: ^7.24.0
        version: 7.24.0
packages:
  react@16.14.0: {}
'''

PNPM_V6 = "lockfileVersion: '6.0'\ndependencies:\n  react:\n    specifier: ^18.2.0\n    version: 18.2.0\n"


def test_package_lock_reads_hoisted_copies():
    assert lockfiles.parse_package_lock(PACKAGE_LOCK) == {"react": "18.2.0", "@babel/core": "7.24.0"}
    assert lockfiles.parse_package_lock('{"lockfileVersion": 1, "dependencies": {}}') == {}


def test_yarn_v1_and_berry():
    assert lockfiles.parse_yarn_lock(YARN_V1) == {"@babel/core": "7.24.0", "debug": "4.3.4"}
    assert lockfiles.parse_yarn_lock(YARN_BERRY) == {"debug": "4.3.4"}


def test_pnpm_reads_root_dependencies():
    assert lockfiles.parse_pnpm_lock(PNPM_V9) == {"react-dom": "18.2.0", "@babel/core": "7.24.0"}
    assert lockfiles.parse_pnpm_lock(PNPM_V6) == {"react": "18.2.0"}
    # pnpm 10 puts its own package-manager lock in a first document
    first = "lockfileVersion: '9.0'\nimporters:\n  .:\n    dependencies:\n      pnpm: {version: 10.0.0}\n---\n"
    assert lockfiles.parse_pnpm_lock(first + PNPM_V6) == {"react": "18.2.0"}


def test_detect_and_read_keep_ecosystems_apart():
    names = ["package-lock.json", "pnpm-lock.yaml", "poetry.lock", "requirements.txt"]
    assert lockfiles.detect_lockfiles(names) == ["poetry.lock", "pnpm-lock.yaml", "package-lock.json"]
    files = {
        "poetry.lock": '[[package]]\nname = "react"\nversion = "0.1"\n',
        "package-lock.json": PACKAGE_LOCK,
        "pnpm-lock.yaml": "{not: [valid",
    }
    npm = lockfiles.read_packages(files.get, names, "npm")
    assert npm["react"].value == "18.2.0" and npm["react"].ecosystem == "npm"
    assert lockfiles.read_packages(files.get, names, "pypi")["react"].value == "0.1"
