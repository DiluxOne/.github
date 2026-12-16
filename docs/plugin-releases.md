# Plugin releases

How a DiluxOne plugin goes from `main` to its users. How its version is decided, its changelog written and a release accepted and published is in [CONTRIBUTING.md](../CONTRIBUTING.md#how-a-change-becomes-a-version); this page is how its development builds are tried before anything is published.

## Before a release

### Development builds, and how DiluxOne's own sites use them

Every push to `main` of a DiluxOne plugin publishes a **development build**: a zip of the plugin as it is on `main`, versioned `X.Y.Z-dev.N`, on the repository's Releases page under the tag `dev`. It is a pre-release. It is not on wordpress.org, and it is replaced by the next push. Anyone can install it: download the zip, then in WordPress go to *Plugins → Add New → Upload Plugin*. A site running `X.Y.Z-dev.N` counts as an active install of the plugin. When `X.Y.Z` is published on wordpress.org, WordPress offers that site the update as for any other plugin, because the release is newer than its development builds.

**DiluxOne's own sites run every plugin this way first.** Every site in the DiluxOne environment that uses DiluxOne plugins (for example pablodiloreto.com and conosur.tech) tries each new development build before anyone else gets it:

1. The development build is installed in the site's **local environment** first, the way that site's repository installs anything.
2. The maintainer tries it there. **Nothing is published without the maintainer's OK**, neither on wordpress.org nor in the Pro plugins' distribution.
3. Once the version is published, the site's local environment updates to it, and production gets it **only through the site's image**, like any other change to the site.

Production may run a development build for a while, as long as it got there through the image. Nothing is ever installed by hand in production, and production changes only when the maintainer asks for it.

## The release issue

### Saying where it was tried

The Release form (`Release X.Y.Z`) has an optional field, **Tried on (WordPress plugins)**: the site and the development build (`X.Y.Z-dev.N`) the maintainer tried, one per line. When it is filled in, the plugin's release notes quote it (`scripts/release-issue.py tried-on`, read only for a kind whose pack says `release: tried-on: true`). It never holds a release: the approval is still the person's acceptance of the issue, and any other kind ignores the field.

## After a release

Publishing a plugin opens nothing in the sites' repositories: no issue or pull request "update <plugin> to X.Y.Z" is opened in them on its own (the maintainer dropped it from #1128 on 2026-12-16). Each site's local environment updates to the published version the way that site's repository installs anything, as step 3 above says.
