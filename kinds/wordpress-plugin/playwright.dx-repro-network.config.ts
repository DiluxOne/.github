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
import { existsSync } from 'node:fs';
import { defineConfig, devices } from '@playwright/test';
import base from './playwright.network.config';

const E2E = './tests/e2e';
// #1545: a repository whose specs are under tests/E2E/, and that has no
// tests/e2e/, runs them from there.
const DIR = !existsSync(E2E) && existsSync('./tests/E2E') ? './tests/E2E' : E2E;
const all = base.projects ?? [];
const SAMPLE = `${DIR.slice(2)}/network/x.spec.ts`;

// Whether a project's testMatch takes a spec: a RegExp is tested, a glob is
// matched against the sample path or any tail of it, a list takes it when
// one entry does, and no testMatch is Playwright's default, which takes it.
// A glob's `**` takes any number of folders, `*` and `?` stay in one name.
const inName = (pattern, text) => {
	if (!pattern) return !text;
	if (pattern[0] === '*') return [...Array(text.length + 1).keys()].some((i) => inName(pattern.slice(1), text.slice(i)));
	return !!text && (pattern[0] === '?' || pattern[0] === text[0]) && inName(pattern.slice(1), text.slice(1));
};
const inPath = (globs, parts) => {
	if (!globs.length) return !parts.length;
	if (globs[0] === '**') return [...Array(parts.length + 1).keys()].some((i) => inPath(globs.slice(1), parts.slice(i)));
	return !!parts.length && inName(globs[0], parts[0]) && inPath(globs.slice(1), parts.slice(1));
};
const tails = SAMPLE.split('/').map((_, i, parts) => parts.slice(i));
const takes = (match) => {
	if (match === undefined) return true;
	if (Array.isArray(match)) return match.some(takes);
	// search() starts at 0 whatever a `g` or `y` flag left in lastIndex.
	if (match instanceof RegExp) return tails.some((tail) => tail.join('/').search(match) !== -1);
	if (typeof match === 'string') return tails.some((tail) => inPath(match.replace(/^\.\//, '').split('/'), tail));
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
	testDir: DIR,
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
			testDir: spec?.testDir ?? base.testDir ?? DIR,
			testMatch: /\.spec\.ts$/,
			testIgnore: [],
			use: { ...devices['Desktop Chrome'], ...(chromium?.use ?? {}) },
		},
	],
});
