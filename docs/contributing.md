# Contributing

Source code, issues and pull requests live in
[dyne/jaromail](https://github.com/dyne/jaromail). Community contact is through
[Dyne's chats and channels](https://dyne.org/linktree).

## Build and test jaromail

```sh
cmake -S . -B out/build -DCMAKE_BUILD_TYPE=Release
cmake --build out/build --parallel
cmake --build out/build --target check-strict
```

See [Builds & releases](releases.md) for dependencies, version assignment and
packaging, and [maintenance inventory](maintenance-inventory.md) for test scope.

`make test` runs the source smoke test and every `extras/test/test-*.sh`
regression. Missing tools produce exit 77 in individual scripts.
`make test-strict` requires every script to run. The mail tests use local
fixtures. See `.github/workflows/pr-tests.yml` for the dependencies, including
host abook and the private Sieve development prefix. Run
`extras/test/inittest.sh` separately to test the installed launcher on `PATH`.

The Make wrappers honor `CC`, `CPPFLAGS`, `CFLAGS`, `LDFLAGS`, `LDLIBS`,
`CCACHE`, `PREFIX` and `DESTDIR`. To disable compiler caching, configure
CMake with `-DCMAKE_C_COMPILER_LAUNCHER=`.

## Work on the website

Use Node.js 24 and Pandoc (for converting the original manual's tables to web
Markdown). From the repository root:

```sh
npm ci
npm run docs:dev
```

Build and check the production site:

```sh
BASE_PATH=/jaromail/ npm run docs:build
BASE_PATH=/jaromail/ npm run docs:check
BASE_PATH=/jaromail/ npm run docs:preview
```

VitePress builds into `docs/.vitepress/dist`. `BASE_PATH` defaults to `/` for
local development. Use `/jaromail/` for the repository's GitHub Pages URL.
The workflow uses GitHub Pages configuration to determine the deployed base.
For a custom domain, configure the domain in repository Pages settings; the
workflow then receives the root base path.

## Content sources

Edit `docs/jaromail-manual.md` for manual content and `docs/jaro.1.md` for the
command reference. `npm run docs:prepare` converts those sources with Pandoc,
splits the manual into chapters, and prepares the original downloads. The
generated content in `docs/.vitepress/content` is ignored by Git; do not edit it.
If the manual's chapter structure changes, update `.vitepress/chapters.mjs`.

The homepage uses VitePress Markdown and frontmatter directly. Its WebM demo
and PNG poster show searches in a synthetic Maildir. Keep the matching
transcript in `docs/workflows.md` in sync when replacing the recording.
The installation, reference and contributor pages use Pandoc like the manual.
The installer source is `build/install-release.sh`; preparation publishes it as
`install.sh` on the website.

Regenerate the installed manpages explicitly after editing their source:

```sh
cmake --build out/build --target man
```

Commit both sources and generated `.1` files. Normal native builds do not
require Node.js or Pandoc and do not regenerate the manuals.

## Deployment

In repository **Settings → Pages → Build and deployment**, select
**GitHub Actions** as the source. The documentation workflow builds and checks
pull requests, and deploys pushes or manual runs on the default branch.
Pull requests never deploy. Build artifacts are uploaded from
`docs/.vitepress/dist` using the standard
[VitePress GitHub Pages workflow](https://vuejs.github.io/vitepress/v1/guide/deploy#github-pages).

## Theme and licenses

The pinned `@dyne/vite-theme` package supplies the Dyne.org design system,
self-hosted fonts, light/dark appearance and VitePress adapter. Its package
archive and provenance are in `.vitepress/vendor/`. No adjacent theme checkout
or unpublished registry package is needed to build this website.

The theme implementation is MIT; its fonts use SIL OFL 1.1 and its included
Dyne marks use CC BY-SA 4.0, attributed to Dyne.org foundation, unmodified.
See the package's `NOTICE.md` for details. The site's manual retains its
own [GFDL notice](manual/shell-environment.md#license); jaromail's
[software licenses](https://github.com/dyne/jaromail/blob/HEAD/COPYING.txt) remain in force.
