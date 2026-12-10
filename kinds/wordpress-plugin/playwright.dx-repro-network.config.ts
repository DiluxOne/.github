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
const all = base.projects ?? [];
const SAMPLE = 'tests/e2e/network/x.spec.ts';

// Whether a project's testMatch takes a spec: a RegExp is tested, a glob is
// matched against the sample path or any tail of it, a list takes it when
// one entry does, and no testMatch is Playwright's default, which takes it.
const glob = (pattern) =>
	new RegExp(
		'^' +
			pattern
				.replace(/[.+^${}()|[\]\\]/g, '\\$&')
				.replace(/\*\*\//g, '\u0000')
				.replace(/\*\*/g, '.*')
				.replace(/\*/g, '[^/]*')
				.replace(/\?/g, '[^/]')
				.replace(/\u0000/g, '(?:.*/)?') +
			'$'
	);
const tails = SAMPLE.split('/').map((_, i, parts) => parts.slice(i).join('/'));
const takes = (match) => {
	if (match === undefined) return true;
	if (Array.isArray(match)) return match.some(takes);
	if (match instanceof RegExp) return tails.some((tail) => new RegExp(match.source, match.flags.replace('g', '')).test(tail));
	if (typeof match === 'string') return tails.some((tail) => glob(match).test(tail));
	return false;
};

// The spec project, by its role (#1038): one no other project depends on
// (nor runs as its teardown), whose testMatch takes a .spec.ts file;
// `chromium` first, else the first.
const depended = new Set(all.flatMap((p) => [...(p.dependencies ?? []), ...(p.teardown ? [p.teardown] : [])]));
const candidates = all.filter((p) => !depended.has(p.name) && takes(p.testMatch));
const spec = candidates.find((p) => p.name === 'chromium') ?? candidates[0];

// The projects it needs, by their own names, in the base's order: its
// dependencies, transitively, and the teardown of each. With no spec
// project, the repository's `setup` and `teardown`, as before. A project
// without a testDir of its own keeps the repository's, not the one below.
const needed = new Set();
const need = (name) => {
	if (needed.has(name)) return;
	const project = all.find((p) => p.name === name);
	if (!project) return;
	needed.add(name);
	(project.dependencies ?? []).forEach(need);
	if (project.teardown) need(project.teardown);
};
if (spec) (spec.dependencies ?? []).forEach(need);
const own = all
	.filter((p) => (spec ? needed.has(p.name) : p.name === 'setup' || p.name === 'teardown'))
	.map((p) => ({ ...p, testDir: p.testDir ?? base.testDir ?? '.' }));
const chromium = spec ?? all.find((p) => p.name === 'chromium');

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
			// A network spec and a reproduction under tests/e2e/network/repro/
			// are inside it.
			testDir: spec?.testDir ?? base.testDir ?? E2E,
			testMatch: /\.spec\.ts$/,
			testIgnore: [],
			use: { ...devices['Desktop Chrome'], ...(chromium?.use ?? {}) },
		},
	],
});
