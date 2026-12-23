/**
 * The repository's Playwright configuration, narrowed to a spec of
 * tests/e2e/single/ on a single site (DiluxOne/.github#1132, the
 * `browser-single` way of kinds/wordpress-plugin/pack.yml): in chromium,
 * with no retries, and a JUnit report the verdict is read from. Neither the
 * repository's setup and teardown projects nor its storage state: a plugin
 * that runs only on a network prepares a network there (its sites, the
 * plugin network-activated), which a single site has not. The browser opens
 * wp-env's tests site, the one its specs change with `tests-cli` (#1144):
 * WP_ENV_TESTS_PORT, else `testsPort` of .wp-env.override.json, else of
 * .wp-env.json, else wp-env's 8889; never the repository's address, which
 * may be its development site. Copied to the repository's root by the way's
 * setup, never committed.
 */
import { existsSync, readFileSync } from 'node:fs';
import { defineConfig, devices } from '@playwright/test';
import base from './playwright.config';

// #1545: tests/E2E/single/ when the repository has it and no tests/e2e/single/.
const SINGLE = !existsSync('./tests/e2e/single') && existsSync('./tests/E2E/single') ? './tests/E2E/single' : './tests/e2e/single';
const testsPortOf = (file) => {
	try {
		const port = JSON.parse(readFileSync(file, 'utf8')).testsPort;
		return Number.isInteger(port) && port > 0 ? port : undefined;
	} catch {
		return undefined;
	}
};
const fromEnv = /^[1-9][0-9]{0,4}$/.test(process.env.WP_ENV_TESTS_PORT ?? '') ? Number(process.env.WP_ENV_TESTS_PORT) : undefined;
const TESTS_URL = `http://localhost:${fromEnv ?? testsPortOf('.wp-env.override.json') ?? testsPortOf('.wp-env.json') ?? 8889}`;

export default defineConfig({
	...base,
	use: { ...base.use, baseURL: TESTS_URL },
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
			use: { ...devices['Desktop Chrome'], baseURL: TESTS_URL },
		},
	],
});
