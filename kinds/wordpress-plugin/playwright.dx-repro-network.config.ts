/**
 * The repository's network Playwright configuration, narrowed to one spec
 * the "Test first" check runs (DiluxOne/.github#1032): a spec under
 * tests/e2e/network/, in chromium, with no retries, and a JUnit report the
 * verdict is read from, as playwright.dx-repro.config.ts does for the
 * single site. Built on the repository's own playwright.network.config, so
 * the spec reaches the network's sites at the addresses its network suite
 * uses. Copied to the repository's root by the `browser-network` way's
 * setup (kinds/wordpress-plugin/pack.yml), never committed.
 */
import { defineConfig, devices } from '@playwright/test';
import base from './playwright.network.config';

const E2E = './tests/e2e';
// The repository's setup and teardown projects, where they were: a project
// without a testDir of its own keeps the repository's, not the one below.
const own = (base.projects ?? [])
	.filter((p) => p.name === 'setup' || p.name === 'teardown')
	.map((p) => ({ ...p, testDir: p.testDir ?? base.testDir ?? '.' }));
const chromium = (base.projects ?? []).find((p) => p.name === 'chromium');

export default defineConfig({
	...base,
	testDir: E2E,
	retries: 0,
	// build/ is the one folder the confined user can write.
	outputDir: 'build/dx-repro-results',
	reporter: [['junit', { outputFile: 'build/dx-repro-junit.xml' }], ['line']],
	projects: [
		...own,
		{
			...(chromium ?? {}),
			name: 'chromium',
			testDir: E2E,
			testMatch: /\.spec\.ts$/,
			testIgnore: [],
			use: { ...devices['Desktop Chrome'], ...(chromium?.use ?? {}) },
		},
	],
});
