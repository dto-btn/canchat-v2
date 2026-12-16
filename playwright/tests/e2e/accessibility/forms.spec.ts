import { test, expect } from '@playwright/test';
import { createServer, type ViteDevServer } from 'vite';
import { svelte, vitePreprocess } from '@sveltejs/vite-plugin-svelte';
import { resolve } from 'node:path';

let server: ViteDevServer;
let baseURL: string;

test.describe.configure({ mode: 'default' });

test.beforeAll(async () => {
	server = await createServer({
		configFile: false,
		optimizeDeps: {
			noDiscovery: true,
			include: ['lowlight', 'highlight.js/lib/core', 'turndown']
		},
		define: { APP_VERSION: '"test"', APP_BUILD_HASH: '"test"' },
		resolve: { alias: { $lib: resolve('src/lib') } },
		server: { host: '127.0.0.1', port: 0, watch: null, hmr: false },
		plugins: [
			svelte({ configFile: false, preprocess: vitePreprocess() }),
			{
				name: 'accessibility-form-fixture',
				resolveId(id) {
					if (id === '$app/environment') return '\0test-environment';
				},
				load(id) {
					if (id === '\0test-environment')
						return 'export const browser = true; export const dev = true;';
				},
				configureServer(server) {
					server.middlewares.use('/__accessibility-forms', async (_request, response, next) => {
						try {
							response.setHeader('Content-Type', 'text/html');
							response.end(
								await server.transformIndexHtml(
									'/__accessibility-forms',
									`<!doctype html><html lang="en"><body><main id="fixture"></main>
							<script type="module">
								import { createInstance } from '/node_modules/i18next/dist/esm/i18next.js';
								import { writable } from '/node_modules/svelte/src/runtime/store/index.js';
								import { Toaster } from '/node_modules/svelte-sonner/dist/index.js';
								import IssueModal from '/src/lib/components/common/IssueModal.svelte';
								import SuggestionModal from '/src/lib/components/common/SuggestionModal.svelte';
								import RateComment from '/src/lib/components/chat/Messages/RateComment.svelte';
								import RichTextInput from '/src/lib/components/common/RichTextInput.svelte';
								import fr from '/src/lib/i18n/locales/fr-CA/translation.json?import';
								import '/src/tailwind.css?import';
								import '/src/app.css?import';
								const params = new URLSearchParams(location.search);
								const locale = params.get('locale') || 'en-GB';
								const i18n = createInstance();
								await i18n.init({
									lng: locale, fallbackLng: 'en-GB', returnEmptyString: false,
									interpolation: { escapeValue: false },
									resources: { 'fr-CA': { translation: fr } }
								});
								const components = { issue: IssueModal, suggestion: SuggestionModal, rating: RateComment, composer: RichTextInput };
								const Component = components[params.get('form')];
								new Toaster({ target: document.body });
								new Component({
									target: document.getElementById('fixture'),
									context: new Map([['i18n', writable(i18n)]]),
									props: params.get('form') === 'composer'
										? { id: 'chat-input', messageInput: true, ariaLabel: 'Type your message here' }
										: { show: true, message: { id: 'test', annotation: { rating: 1 } } }
								});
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
	if (!address || typeof address === 'string') {
		throw new Error('Expected the accessibility fixture server to listen on a TCP port');
	}
	baseURL = `http://127.0.0.1:${address.port}`;
}, 60_000);

test.afterAll(async () => {
	server?.httpServer?.closeAllConnections();
	await server?.close();
});

for (const locale of ['en-GB', 'fr-CA']) {
	for (const form of ['issue', 'suggestion']) {
		test(`${form} upload errors are linked, announced and cleared in ${locale}`, async ({
			page
		}) => {
			await page.goto(`${baseURL}/__accessibility-forms?form=${form}&locale=${locale}`);
			const input = page.locator(`#${form}-files`);
			await expect(input).toBeAttached({ timeout: 30_000 });
			await expect(input).toHaveAttribute('accept', 'image/png,image/jpeg,image/gif,image/webp');
			await expect(input).toHaveAccessibleName(
				locale === 'fr-CA' ? 'Choisir les fichiers à téléverser' : 'Choose files to upload'
			);
			await page.keyboard.press('Tab');
			for (const theme of ['light', 'dark']) {
				await page.evaluate((theme) => {
					document.documentElement.classList.toggle('dark', theme === 'dark');
				}, theme);
				for (const textarea of await page.locator('textarea').all()) {
					await textarea.focus();
					await expect(textarea).toHaveCSS('outline-style', 'solid');
					await expect(textarea).toHaveCSS('outline-width', '2px');
					await expect(textarea).toHaveCSS(
						'outline-color',
						theme === 'dark' ? 'rgb(128, 199, 255)' : 'rgb(0, 94, 168)'
					);
				}
			}
			const error = page.locator(`#${form}-files-error`);
			const typeError =
				locale === 'fr-CA'
					? 'Seules les images PNG, JPEG, GIF et WebP sont autorisées.'
					: 'Only PNG, JPEG, GIF, and WebP images are allowed.';
			for (const mimeType of [
				'text/plain',
				'image/svg+xml',
				'image/heic',
				'image/bmp',
				'image/avif',
				'image/tiff',
				''
			]) {
				await input.setInputFiles({
					name: 'invalid',
					mimeType,
					buffer: Buffer.from('invalid')
				});
				await expect(error).toHaveAttribute('role', 'alert');
				await expect(error).toHaveText(typeError);
				await expect(input).toHaveAttribute('aria-invalid', 'true');
				await expect(input).toHaveAccessibleDescription(typeError);
			}
			await input.setInputFiles([
				{ name: 'valid.png', mimeType: 'image/png', buffer: Buffer.from('image') },
				{ name: 'invalid.svg', mimeType: 'image/svg+xml', buffer: Buffer.from('invalid') }
			]);
			await expect(error).toHaveText(typeError);
			await expect(input).toHaveJSProperty('value', '');
			await input.setInputFiles(
				Array.from({ length: 4 }, (_, index) => ({
					name: `${index}.png`,
					mimeType: 'image/png',
					buffer: Buffer.from('image')
				}))
			);
			await expect(error).toHaveText(
				locale === 'fr-CA'
					? 'Vous pouvez téléverser un maximum de 3 fichiers.'
					: 'You can only upload up to 3 files'
			);
			for (const mimeType of ['image/png', 'image/jpeg', 'image/gif', 'image/webp']) {
				await input.setInputFiles({
					name: 'valid',
					mimeType,
					buffer: Buffer.from('image')
				});
				await expect(error).toHaveCount(0);
				await expect(input).not.toHaveAttribute('aria-invalid');
				await expect(input).not.toHaveAttribute('aria-describedby');
				await expect(input).toHaveJSProperty('value', 'C:\\fakepath\\valid');
			}
		});

		test(`${form} submission errors are localized and announced in ${locale}`, async ({ page }) => {
			let status = 400;
			await page.route(`**/api/v1/email/${form}`, async (route) => {
				if (status === 0) {
					await route.abort();
				} else if (status === 200) {
					await route.fulfill({ status, json: { success: true, messageId: 'test' } });
				} else {
					await route.fulfill({ status, contentType: 'text/plain', body: 'private server detail' });
				}
			});
			await page.goto(`${baseURL}/__accessibility-forms?form=${form}&locale=${locale}`);
			await page.locator('#description').fill('Test description');
			if (form === 'issue') await page.locator('#stepsToReproduce').fill('Test steps');
			const input = page.locator(`#${form}-files`);
			await input.setInputFiles({
				name: 'invalid.png',
				mimeType: 'image/png',
				buffer: Buffer.from('not a PNG')
			});
			const submit = page.locator('form button[type="submit"]');
			const messages: Record<number, [string, string]> = {
				400: [
					'Check your attachments: only PNG, JPEG, GIF, and WebP images are allowed, with a maximum of 3 files.',
					"Vérifiez vos pièces jointes : seules les images PNG, JPEG, GIF et WebP sont autorisées, jusqu'à un maximum de 3 fichiers."
				],
				413: [
					'Your report is too large. Reduce its size and try again.',
					'Votre signalement est trop volumineux. Réduisez sa taille et réessayez.'
				],
				429: [
					"You've sent too many reports. Please wait up to one hour before trying again.",
					"Vous avez envoyé trop de signalements. Veuillez attendre jusqu'à une heure avant de réessayer."
				],
				502: [
					'The email service could not confirm submission. Please try again later.',
					"Le service de courriel n'a pas pu confirmer l'envoi. Veuillez réessayer plus tard."
				],
				504: [
					'The request timed out. Your report may have been sent; check before trying again.',
					'Le délai de la demande a expiré. Votre signalement a peut-être été envoyé; vérifiez avant de réessayer.'
				]
			};
			for (status of [400, 413, 429, 502, 504, 503, 0]) {
				const message =
					messages[status]?.[locale === 'fr-CA' ? 1 : 0] ??
					(locale === 'fr-CA'
						? form === 'issue'
							? 'Échec de la soumission du problème. Veuillez réessayer plus tard.'
							: 'Échec de la soumission de la suggestion. Veuillez réessayer plus tard.'
						: `Failed to submit ${form}. Please try again later.`);
				const requestFinished =
					status === 0
						? page.waitForEvent('requestfailed', {
								predicate: (request) => request.url().endsWith(`/api/v1/email/${form}`)
							})
						: page.waitForResponse((response) => response.url().endsWith(`/api/v1/email/${form}`));
				await submit.focus();
				await page.keyboard.press('Enter');
				await requestFinished;
				const toast = page
					.locator('[data-sonner-toast][role="status"]')
					.filter({ hasText: message });
				await expect(toast.last()).toBeVisible();
				await expect(toast.last()).toHaveAttribute('aria-live', 'polite');
				await expect(page.locator('#description')).toHaveValue('Test description');
				await expect(submit).toBeEnabled();
				if (status === 400) {
					await expect(input).toHaveAccessibleDescription(message);
					await expect(page.locator(`#${form}-files-error`)).toHaveAttribute('role', 'alert');
				}
			}
			await expect(page.getByText('private server detail')).toHaveCount(0);
			status = 200;
			await submit.focus();
			await page.keyboard.press('Enter');
			await expect(page.locator('#description')).toHaveCount(0);
		});

		test(`${form} reports omitted attachments in ${locale}`, async ({ page }) => {
			let omittedAttachments: string[] | undefined;
			await page.route(`**/api/v1/email/${form}`, async (route) => {
				await route.fulfill({
					json: { success: true, messageId: 'test', omittedAttachments }
				});
			});
			for (omittedAttachments of [['écran.png', 'photo&<b>.jpg'], [], undefined]) {
				await page.goto(`${baseURL}/__accessibility-forms?form=${form}&locale=${locale}`);
				await page.locator('#description').fill('Test description');
				if (form === 'issue') await page.locator('#stepsToReproduce').fill('Test steps');
				await page.locator('form button[type="submit"]').focus();
				await page.keyboard.press('Enter');
				await expect(page.locator('#description')).toHaveCount(0);

				if (omittedAttachments?.length) {
					const message =
						locale === 'fr-CA'
							? "Votre signalement a été envoyé, mais ces pièces jointes étaient trop volumineuses et n'ont pas été envoyées : écran.png, photo&<b>.jpg"
							: 'Your report was submitted, but these attachments were too large and were not sent: écran.png, photo&<b>.jpg';
					const warning = page.locator('[data-sonner-toast][data-type="warning"]');
					await expect(warning).toHaveText(
						new RegExp(message.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
					);
					await expect(warning).toHaveAttribute('aria-live', 'assertive');
					await expect(warning.locator('[data-title] b')).toHaveCount(0);
					await expect(page.locator('[data-sonner-toast][data-type="success"]')).toHaveCount(0);
					if (form === 'issue' && locale === 'en-GB') {
						await page.waitForTimeout(4200);
						await expect(warning).toBeVisible();
					}
					await warning
						.getByRole('button', { name: locale === 'fr-CA' ? 'Fermer' : 'Close' })
						.click();
					await expect(warning).toHaveCount(0);
				} else {
					await expect(page.locator('[data-sonner-toast][data-type="success"]')).toBeVisible();
					await expect(page.locator('[data-sonner-toast][data-type="warning"]')).toHaveCount(0);
				}
			}
		});
	}
}

test('rating reasons are labelled and pressed, and the comment is required', async ({ page }) => {
	await page.goto(`${baseURL}/__accessibility-forms?form=rating`);
	const group = page.getByRole('group', { name: 'Why?' });
	await expect(group).toBeVisible({ timeout: 30_000 });
	await expect(group).toHaveAccessibleDescription(
		'Fields marked with an asterisk (*) are required.'
	);
	const reason = group.getByRole('button', { name: 'Accurate information', exact: true });
	await expect(reason).toHaveAttribute('aria-pressed', 'false');
	await reason.click();
	await expect(reason).toHaveAttribute('aria-pressed', 'true');
	const comment = page.getByRole('textbox', { name: 'Comment' });
	await expect(comment).toHaveAttribute('required', '');
	const save = page.getByRole('button', { name: 'Save', exact: true });
	await expect(save).toBeDisabled();
	await page.getByRole('button', { name: '8', exact: true }).click();
	await comment.fill('Helpful answer');
	await expect(save).toBeEnabled();
	await comment.fill('   ');
	await expect(save).toBeDisabled();
});

test('message editor does not autofocus on load or refresh but remains keyboard accessible', async ({
	page
}) => {
	await page.goto(`${baseURL}/__accessibility-forms?form=composer`);
	for (const refresh of [false, true]) {
		if (refresh) await page.reload();
		const input = page.locator('#chat-input[contenteditable="true"]');
		await expect(input).toBeVisible({ timeout: 30_000 });
		await expect(input).not.toBeFocused();
		await page.keyboard.press('Tab');
		await expect(input).toBeFocused();
		await expect(input).toHaveCSS('outline-style', 'solid');
		await expect(input).toHaveCSS('outline-color', 'rgb(0, 94, 168)');
	}
});
