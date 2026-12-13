/**
 * The repository's Playwright configuration, narrowed to a spec of
 * tests/e2e/single/ on a single site (DiluxOne/.github#1132, the
 * `browser-single` way of kinds/wordpress-plugin/pack.yml): in chromium,
 * with no retries, and a JUnit report the verdict is read from. Neither the
 * repository's setup and teardown projects nor its storage state: a plugin
 * that runs only on a network prepares a network there (its sites, the
 * plugin network-activated), which a single site has not. Its address stays
 * the repository's. Copied to the repository's root by the way's setup,
 * never committed.
 */
import { defineConfig, devices } from '@playwright/test';
import base from './playwright.config';

const SINGLE = './tests/e2e/single';

export default defineConfig({
	...base,
	testDir: SINGLE,
	retries: 0,
	// build/ is the one folder the reproduction's user can write.
	outputDir: 'build/dx-repro-results',
	reporter: [['junit', { outputFile: 'build/dx-repro-junit.xml' }], ['line']],
	projects: [
		{
			name: 'chromium',
			testDir: SINGLE,
			testMatch: /\.spec\.ts$/,
			testIgnore: [],
			use: { ...devices['Desktop Chrome'], baseURL: base.use?.baseURL },
		},
	],
});
