import { test, expect, type Locator, type Page } from '@playwright/test';
import { createServer, type ViteDevServer } from 'vite';
import { svelte, vitePreprocess } from '@sveltejs/vite-plugin-svelte';
import { readdirSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import fr from '../../../../src/lib/i18n/locales/fr-CA/translation.json' with { type: 'json' };

let server: ViteDevServer;
let baseURL: string;
let cacheDir: string | undefined;

const t = (locale: string, key: keyof typeof fr) => (locale === 'fr-CA' ? fr[key] || key : key);

test.describe.configure({ mode: 'default' });

test.beforeAll(async () => {
	test.setTimeout(60_000);
	cacheDir = await mkdtemp(join(tmpdir(), 'canchat-reflow-vite-'));
	server = await createServer({
		configFile: false,
		cacheDir,
		optimizeDeps: {
			noDiscovery: true,
			holdUntilCrawlEnd: false,
			include: [
				'lowlight',
				'highlight.js/lib/core',
				'turndown',
				'dayjs',
				'dayjs/plugin/duration',
				'dayjs/plugin/isToday',
				'dayjs/plugin/isYesterday',
				'dayjs/plugin/relativeTime',
				...readdirSync(resolve('node_modules/dayjs/locale'))
					.filter((name) => name.endsWith('.js'))
					.map((name) => `dayjs/locale/${name.slice(0, -3)}`),
				'file-saver',
				'@braintree/sanitize-url',
				'js-sha256',
				'panzoom',
				'sanitize-html'
			]
		},
		define: { APP_VERSION: '"test"', APP_BUILD_HASH: '"test"' },
		resolve: { alias: { $lib: resolve('src/lib') } },
		server: { host: '127.0.0.1', port: 0, watch: null, hmr: false },
		plugins: [
			svelte({ configFile: false, preprocess: vitePreprocess() }),
			{
				name: 'reflow-fixture',
				resolveId(id) {
					if (id === '$app/environment') return '\0reflow-environment';
				},
				load(id) {
					if (id === '\0reflow-environment')
						return 'export const browser = true; export const dev = false;';
				},
				configureServer(server) {
					server.middlewares.use('/__reflow', async (_request, response, next) => {
						try {
							response.setHeader('Content-Type', 'text/html');
							response.end(
								await server.transformIndexHtml(
									'/__reflow',
									`<!doctype html><html lang="en"><head>
									<meta name="viewport" content="width=device-width, initial-scale=1" />
									</head><body><div id="fixture"></div><script type="module">
										import Fixture from '/playwright/fixtures/Reflow.svelte';
										import '/src/tailwind.css?import';
										import '/src/app.css?import';
										new Fixture({ target: document.getElementById('fixture') });
									</script></body></html>`
								)
							);
						} catch (error) {
							next(error);
						}
					});
				}
			}
		]
	});
	await server.listen();
	const address = server.httpServer?.address();
	if (!address || typeof address === 'string') throw new Error('Expected a TCP fixture server');
	baseURL = `http://127.0.0.1:${address.port}`;
});

test.afterAll(async () => {
	try {
		const httpServer = server?.httpServer;
		if (httpServer && 'closeAllConnections' in httpServer) {
			httpServer.closeAllConnections();
		}
		await server?.close();
	} finally {
		if (cacheDir) await rm(cacheDir, { recursive: true, force: true });
	}
});

test.beforeEach(async ({ page }) => {
	await page.route('**/api/v1/chats/*/messages/*/response-language', (route) =>
		route.fulfill({ json: {} })
	);
});

async function chooseLanguage(page: Page, response: Locator, label: string) {
	await response.getByRole('button', { name: /^Response language:/ }).click();
	await page.getByRole('menuitemradio', { name: label, exact: true }).click();
}

async function expectNoHorizontalScroll(page: Page) {
	const dimensions = await page.evaluate(() => ({
		viewportWidth: window.innerWidth,
		width: document.documentElement.clientWidth,
		scrollWidth: document.documentElement.scrollWidth
	}));
	expect(dimensions.viewportWidth).toBe(page.viewportSize()?.width);
	expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.width);
}

async function expectControlsFit(container: Locator) {
	const overflow = await container.evaluate((element) => {
		const bounds = element.getBoundingClientRect();
		return {
			scrollWidth: element.scrollWidth,
			width: element.clientWidth,
			clipped: Array.from(element.querySelectorAll('button')).flatMap((button) => {
				const rect = button.getBoundingClientRect();
				return rect.left < bounds.left - 1 || rect.right > bounds.right + 1
					? [button.getAttribute('aria-label') || button.textContent || button.id]
					: [];
			})
		};
	});
	expect(overflow.clipped).toEqual([]);
	expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.width + 1);
}

for (const locale of ['en-GB', 'fr-CA']) {
	for (const width of [320, 1280]) {
		test(`message actions reflow at ${width}px in ${locale}`, async ({ page }) => {
			await page.setViewportSize({ width, height: 800 });
			await page.goto(`${baseURL}/__reflow?locale=${locale}`);
			const actions = page.locator('#message-response .buttons');
			const regenerate = actions.getByRole('button', {
				name: t(locale, 'Regenerate'),
				exact: true
			});
			await expect(regenerate).toBeVisible({ timeout: 30_000 });
			await expect(page.locator('html')).toHaveAttribute('lang', locale);
			await expectControlsFit(actions);
			await expectNoHorizontalScroll(page);
			const rows = await actions.evaluate((element) => {
				const buttons = Array.from(element.querySelectorAll('button'), (button) =>
					button.getBoundingClientRect()
				)
					.filter((rect) => rect.width > 0 && rect.height > 0)
					.sort((a, b) => a.top - b.top);
				let rows = 0;
				let rowBottom = -Infinity;
				// Buttons of different heights can share a row despite having different top positions.
				for (const rect of buttons) {
					if (rect.top >= rowBottom) {
						rows++;
						rowBottom = rect.bottom;
					} else {
						rowBottom = Math.min(rowBottom, rect.bottom);
					}
				}
				return rows;
			});
			if (width === 320) expect(rows).toBeGreaterThan(1);
			else expect(rows).toBe(1);
			await regenerate.click();
			await expect(page.getByRole('status', { name: 'Regenerations' })).toHaveText('1');
			expect(await page.evaluate(() => window.scrollX)).toBe(0);
		});

		for (const bubbles of [true, false]) {
			test(`message edit controls fit at ${width}px in ${locale} with bubbles ${bubbles}`, async ({
				page
			}) => {
				await page.setViewportSize({ width, height: 800 });
				await page.goto(`${baseURL}/__reflow?locale=${locale}${bubbles ? '' : '&no-bubbles'}`);
				const response = page.locator('#message-response');
				await response.getByRole('button', { name: t(locale, 'Edit'), exact: true }).click();
				await expect(response.locator('textarea')).toBeVisible();
				await expectControlsFit(response.locator('textarea').locator('..'));
				await expectNoHorizontalScroll(page);
				await response.locator('#close-edit-message-button').click();
				const prompt = page.locator('#message-prompt');
				await prompt.hover();
				await prompt.getByRole('button', { name: t(locale, 'Edit'), exact: true }).click();
				await expect(prompt.locator('textarea')).toBeVisible();
				await expectControlsFit(prompt.locator('textarea').locator('../..'));
				await expectNoHorizontalScroll(page);
			});
		}
	}

	test(`multiple model responses stack without horizontal scrolling at 320px in ${locale}`, async ({
		page
	}) => {
		await page.setViewportSize({ width: 320, height: 800 });
		await page.goto(`${baseURL}/__reflow?locale=${locale}&multi`);
		const responses = page.locator('[id^="responses-container-"]');
		await expect(responses.locator('.buttons')).toHaveCount(2, { timeout: 30_000 });
		expect(await responses.evaluate((element) => element.scrollWidth)).toBeLessThanOrEqual(
			await responses.evaluate((element) => element.clientWidth)
		);
		for (const actions of await responses.locator('.buttons').all())
			await expectControlsFit(actions);
		const first = await page.locator('#message-response').boundingBox();
		const second = await page.locator('#message-alternative').boundingBox();
		if (!first || !second) throw new Error('Expected both model responses to have a layout');
		expect(second.y).toBeGreaterThanOrEqual(first.y + first.height);
		await expectNoHorizontalScroll(page);
		await page
			.locator('#message-response')
			.getByRole('button', {
				name: t(locale, 'Edit'),
				exact: true
			})
			.click();
		const editor = page.locator('#message-response textarea');
		await expect(editor).toBeVisible();
		await expectControlsFit(editor.locator('..'));
		await expectNoHorizontalScroll(page);
	});

	test(`multiple model responses remain side by side on desktop in ${locale}`, async ({ page }) => {
		await page.setViewportSize({ width: 1280, height: 800 });
		await page.goto(`${baseURL}/__reflow?locale=${locale}&multi`);
		await expect(page.locator('[id^="responses-container-"] .buttons')).toHaveCount(2, {
			timeout: 30_000
		});
		const first = await page.locator('#message-response').boundingBox();
		const second = await page.locator('#message-alternative').boundingBox();
		if (!first || !second) throw new Error('Expected both model responses to have a layout');
		expect(second.x).toBeGreaterThan(first.x);
		expect(Math.abs(second.y - first.y)).toBeLessThan(1);
		await expectNoHorizontalScroll(page);
	});
}

test('fixture defaults to English document language', async ({ page }) => {
	await page.goto(`${baseURL}/__reflow`);
	await expect(page.locator('html')).toHaveAttribute('lang', 'en-GB', { timeout: 30_000 });
});

test('response language can be selected and reset without changing the page language', async ({
	page
}) => {
	await page.goto(`${baseURL}/__reflow?locale=en-GB`);
	const response = page.locator('#message-response');
	const content = response.locator('[data-response-content]');
	const language = response.getByRole('button', { name: /^Response language:/ });
	await expect(language).toBeVisible({ timeout: 30_000 });
	await expect(language).toHaveText('Auto');
	await expect(language).toHaveAccessibleName('Response language: Same as page language');
	await expect(content).not.toHaveAttribute('lang');
	await chooseLanguage(page, response, 'Français');
	await expect(content).toHaveAttribute('lang', 'fr');
	await expect(language).toHaveText('FR');
	await expect(language).toHaveAccessibleName('Response language: Français');
	await expect(page.getByLabel('History response language')).toHaveText('fr');
	await expect(page.locator('html')).toHaveAttribute('lang', 'en-GB');
	await chooseLanguage(page, response, 'Same as page language');
	await expect(content).not.toHaveAttribute('lang');
	await expect(language).toHaveText('Auto');
	await expect(page.getByLabel('History response language')).toHaveText('page');
});

test('a saved response language is restored independently of the French UI', async ({ page }) => {
	await page.goto(`${baseURL}/__reflow?locale=fr-CA&responseLanguage=en&readonly`);
	const response = page.locator('#message-response');
	await expect(response.locator('[data-response-content]')).toHaveAttribute('lang', 'en', {
		timeout: 30_000
	});
	await expect(response.getByRole('button', { name: 'Langue de la réponse' })).toHaveCount(0);
});

test('temporary chat language changes stay local', async ({ page }) => {
	let chatRequests = 0;
	await page.route('**/api/v1/chats/**', async (route) => {
		chatRequests++;
		await route.fulfill({ json: {} });
	});
	await page.goto(`${baseURL}/__reflow?full&temporary`);
	const response = page.locator('#message-response');
	const language = response.getByRole('button', { name: /^Response language:/ });
	await expect(language).toBeVisible({ timeout: 30_000 });
	await chooseLanguage(page, response, 'Français');
	await expect(response.locator('[data-response-content]')).toHaveAttribute('lang', 'fr');
	await expect(page.getByLabel('History response language')).toHaveText('fr');
	expect(chatRequests).toBe(0);
});

test('a failed response language save restores the previous selection', async ({ page }) => {
	await page.route('**/api/v1/chats/*/messages/*/response-language', (route) =>
		route.fulfill({ status: 500, json: { detail: 'Save failed' } })
	);
	await page.goto(`${baseURL}/__reflow?full&responseLanguage=en`);
	const response = page.locator('#message-response');
	const language = response.getByRole('button', { name: /^Response language:/ });
	await expect(language).toBeVisible({ timeout: 30_000 });
	await chooseLanguage(page, response, 'Français');
	await expect(response.locator('[data-response-content]')).toHaveAttribute('lang', 'en');
	await expect(page.getByLabel('History response language')).toHaveText('en');
	await expect(language).toHaveText('EN');
	await expect(language).toHaveAccessibleName('Response language: English');
	await expect(page.getByText('Could not save response language. Please try again.')).toBeVisible();
	await language.click();
	await expect(page.getByRole('menuitemradio', { name: 'English' })).toHaveAttribute(
		'aria-checked',
		'true'
	);
});

test('rapid language changes preserve focus and save the latest choice after a failure', async ({
	page
}) => {
	let releaseFirst: () => void = () => {};
	const firstRequest = new Promise<void>((resolve) => {
		releaseFirst = resolve;
	});
	const requests: (string | null)[] = [];
	await page.route('**/api/v1/chats/*/messages/*/response-language', async (route) => {
		requests.push(route.request().postDataJSON().language);
		if (requests.length === 1) {
			await firstRequest;
			await route.fulfill({ status: 500, json: { detail: 'Save failed' } });
		} else {
			await route.fulfill({ json: {} });
		}
	});
	try {
		await page.goto(`${baseURL}/__reflow?full&responseLanguage=en`);
		const response = page.locator('#message-response');
		const trigger = response.getByRole('button', { name: /^Response language:/ });
		await expect(trigger).toBeVisible({ timeout: 30_000 });
		await chooseLanguage(page, response, 'Français');
		await expect.poll(() => requests).toEqual(['fr']);
		await expect(trigger).toBeFocused();
		await expect(trigger).toHaveAttribute('aria-busy', 'true');
		await chooseLanguage(page, response, 'English');
		await chooseLanguage(page, response, 'Same as page language');
		await expect(trigger).toBeFocused();
		await expect(page.getByLabel('History response language')).toHaveText('page');
		expect(requests).toEqual(['fr']);
		releaseFirst();
		await expect.poll(() => requests).toEqual(['fr', null]);
		await expect(trigger).toHaveAttribute('aria-busy', 'false');
		await expect(trigger).toBeFocused();
		await expect(response.locator('[data-response-content]')).not.toHaveAttribute('lang');
		await expect(page.getByLabel('History response language')).toHaveText('page');
	} finally {
		releaseFirst();
	}
});

test('an invalid saved language falls back to the page language', async ({ page }) => {
	await page.goto(`${baseURL}/__reflow?responseLanguage=invalid`);
	const response = page.locator('#message-response');
	await expect(response.locator('[data-response-content]')).not.toHaveAttribute('lang', {
		timeout: 30_000
	});
	await response.getByRole('button', { name: /^Response language:/ }).click();
	await expect(page.getByRole('menuitemradio', { name: 'Same as page language' })).toHaveAttribute(
		'aria-checked',
		'true'
	);
});

for (const theme of ['light', 'dark']) {
	test(`response language menu has usable contrast in ${theme} mode`, async ({ page }) => {
		await page.goto(`${baseURL}/__reflow?locale=fr-CA`);
		await page.evaluate((dark) => {
			document.documentElement.classList.toggle('dark', dark);
			document.body.style.backgroundColor = dark ? '#171717' : '#ffffff';
		}, theme === 'dark');
		const trigger = page.getByRole('button', { name: /^Langue de la réponse:/ });
		await expect(trigger).toBeVisible({ timeout: 30_000 });
		await expect(trigger).toHaveAccessibleName(
			'Langue de la réponse: Identique à la langue de la page'
		);
		const contrast = (foreground: string, background: string) => {
			const luminance = (colour: string) => {
				const channels = colour
					.match(/[\d.]+/g)
					?.slice(0, 3)
					.map(Number);
				if (!channels || channels.length !== 3) throw new Error(`Unexpected colour: ${colour}`);
				const [r, g, b] = channels.map((channel) => {
					const normalized = channel / 255;
					return normalized <= 0.04045 ? normalized / 12.92 : ((normalized + 0.055) / 1.055) ** 2.4;
				});
				return 0.2126 * r + 0.7152 * g + 0.0722 * b;
			};
			const a = luminance(foreground);
			const b = luminance(background);
			return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
		};
		const triggerColours = await trigger.evaluate((element) => {
			const style = getComputedStyle(element);
			const icon = element.querySelector('svg');
			if (!icon) throw new Error('Expected globe icon');
			return {
				background: getComputedStyle(document.body).backgroundColor,
				text: style.color,
				icon: getComputedStyle(icon).stroke
			};
		});
		expect(contrast(triggerColours.text, triggerColours.background)).toBeGreaterThanOrEqual(4.5);
		expect(contrast(triggerColours.icon, triggerColours.background)).toBeGreaterThanOrEqual(3);
		await trigger.click();
		const menu = page.getByRole('menu');
		const colours = await menu.evaluate((element) => {
			const style = getComputedStyle(element);
			return { text: style.color, background: style.backgroundColor };
		});
		expect(contrast(colours.text, colours.background)).toBeGreaterThanOrEqual(4.5);
		await expect(
			page.getByRole('menuitemradio', { name: 'Identique à la langue de la page' })
		).toBeVisible();
		await expect(page.getByRole('menuitemradio', { name: 'Français' })).toHaveAttribute(
			'lang',
			'fr'
		);
	});
}

test('response language is persisted in the chat history', async ({ page }) => {
	let savedLanguage: string | null | undefined;
	await page.route('**/api/v1/chats/reflow/messages/response/response-language', async (route) => {
		savedLanguage = route.request().postDataJSON().language;
		await route.fulfill({ json: {} });
	});
	await page.goto(`${baseURL}/__reflow?full`);
	const response = page.locator('#message-response');
	const language = response.getByRole('button', { name: /^Response language:/ });
	await expect(language).toBeVisible({ timeout: 30_000 });
	await chooseLanguage(page, response, 'Français');
	await expect.poll(() => savedLanguage).toBe('fr');
	await expect(language).toBeEnabled();
	await chooseLanguage(page, response, 'Same as page language');
	await expect.poll(() => savedLanguage).toBeNull();
	await chooseLanguage(page, response, 'Français');
	await expect.poll(() => savedLanguage).toBe('fr');
	await page.goto(`${baseURL}/__reflow?full&responseLanguage=${savedLanguage}`);
	await expect(page.locator('#message-response [data-response-content]')).toHaveAttribute(
		'lang',
		'fr',
		{ timeout: 30_000 }
	);
});

test('response language is reachable and operable with a keyboard', async ({ page }) => {
	await page.goto(`${baseURL}/__reflow`);
	const response = page.locator('#message-response');
	const language = response.getByRole('button', { name: /^Response language:/ });
	await expect(language).toBeVisible({ timeout: 30_000 });
	const group = response.locator('xpath=ancestor::*[@data-keyboard-message]');
	await group.focus();
	expect(
		await response.evaluate((element) => {
			const content = element.querySelector('[data-response-content]');
			const actions = element.querySelector('[data-message-actions]');
			return Boolean(
				content &&
				actions &&
				content.compareDocumentPosition(actions) & Node.DOCUMENT_POSITION_FOLLOWING
			);
		})
	).toBe(true);
	await expect(language).toHaveAttribute('tabindex', '-1');
	await page.keyboard.press('Enter');
	await expect(language).toBeFocused();
	await page.keyboard.press('ArrowRight');
	await expect(language).not.toBeFocused();
	await page.keyboard.press('ArrowLeft');
	await expect(language).toBeFocused();
	await page.keyboard.press('Enter');
	await expect(page.getByRole('menu')).toBeVisible();
	await page.keyboard.press('Escape');
	await expect(language).toBeFocused();
	await page.keyboard.press('Enter');
	await expect(page.getByRole('menuitemradio', { name: 'Same as page language' })).toBeFocused();
	await page.keyboard.press('End');
	await expect(page.getByRole('menuitemradio', { name: 'Français' })).toBeFocused();
	await page.keyboard.press('Enter');
	await expect(response.locator('[data-response-content]')).toHaveAttribute('lang', 'fr');
	await expect(language).toBeFocused();
	await page.keyboard.press('Escape');
	await expect(group).toBeFocused();
});

test('multiple responses do not add language controls to the tab order', async ({ page }) => {
	await page.goto(`${baseURL}/__reflow?multi`);
	const languages = page.getByRole('button', { name: /^Response language:/ });
	await expect(languages).toHaveCount(2, { timeout: 30_000 });
	for (const language of await languages.all()) {
		await expect(language).toHaveAttribute('tabindex', '-1');
	}
	const group = page
		.locator('#message-response')
		.locator('xpath=ancestor::*[@data-keyboard-message]');
	await group.focus();
	await page.keyboard.press('Tab');
	await expect(group.locator('[data-response-content] a').first()).toBeFocused();
});

test('multiple response cards adapt across responsive breakpoints', async ({ page }) => {
	await page.setViewportSize({ width: 639, height: 800 });
	await page.goto(`${baseURL}/__reflow?multi`);
	const responses = page.locator('[id^="responses-container-"]');
	const cards = responses.locator(':scope > div');
	await expect(cards).toHaveCount(2, { timeout: 30_000 });
	await expect(responses).toHaveCSS('flex-direction', 'column');

	for (const width of [640, 767]) {
		await page.setViewportSize({ width, height: 800 });
		await expect(responses).toHaveCSS('flex-direction', 'row');
		await expect
			.poll(async () =>
				responses.evaluate((element) => {
					const card = element.firstElementChild;
					if (!card) throw new Error('Expected a response card');
					return Math.abs(card.getBoundingClientRect().width - element.clientWidth);
				})
			)
			.toBeLessThan(1);
	}

	await page.setViewportSize({ width: 768, height: 800 });
	await expect
		.poll(async () =>
			responses.evaluate((element) => {
				const card = element.firstElementChild;
				if (!card) throw new Error('Expected a response card');
				return card.getBoundingClientRect().width < element.clientWidth - 1;
			})
		)
		.toBe(true);
});
