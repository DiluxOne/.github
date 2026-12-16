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
