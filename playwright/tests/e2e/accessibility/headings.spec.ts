import { test, expect } from '@playwright/test';
import { createInstance } from 'i18next';
import { marked } from 'marked';
import { get, writable } from 'svelte/store';
import { createServer } from 'vite';
import fr from '../../../../src/lib/i18n/locales/fr-CA/translation.json' with { type: 'json' };
import { localizedRoute } from '../../../../src/lib/utils/localizedRoutes';

const rendered = new Map<string, string>();
const layoutSections = [
	[
		'admin',
		'Admin Panel',
		[
			['users', 'Users & Access'],
			['evaluations', 'Evaluations'],
			['functions', 'Functions'],
			['settings', 'Settings']
		]
	],
	[
		'workspace',
		'Workspace',
		[
			['models', 'Models'],
			['knowledge', 'Knowledge'],
			['prompts', 'Prompts'],
			['tools', 'Tools'],
			['metrics', 'Metrics'],
			['functions', 'Functions']
		]
	]
] as const;
const authorCases = [
	{ key: 'delegated', name: 'Alex', messageUser: 'model-agent', showUsername: false },
	{ key: 'different', name: 'Sam', showUsername: false },
	{ key: 'username', name: 'Alex', showUsername: true },
	{ key: 'missing', showUsername: true },
	{ key: 'missing-current', name: 'Sam', showUsername: false }
] as const;

test.beforeAll(async () => {
	test.setTimeout(120000);
	const server = await createServer({
		plugins: [
			{
				name: 'heading-test-terms-content',
				enforce: 'pre',
				transform(source, id) {
					if (id.endsWith('/src/lib/components/layout/Terms.svelte')) {
						// DOMPurify needs a browser; the terms content is irrelevant to title tests.
						return 'export default { $$render: () => "" };';
					}
				}
			}
		],
		server: { middlewareMode: true, watch: null, hmr: false }
	});
	let restoreStores: (() => void) | undefined;
	try {
		const { user, settings, models, WEBUI_NAME, config } = await server.ssrLoadModule(
			'/src/lib/stores/index.ts'
		);
		const original = {
			user: get(user),
			settings: get(settings),
			models: get(models),
			name: get(WEBUI_NAME),
			config: get(config)
		};
		restoreStores = () => {
			user.set(original.user);
			settings.set(original.settings);
			models.set(original.models);
			WEBUI_NAME.set(original.name);
			config.set(original.config);
		};
		const { default: translations } = await server.ssrLoadModule(
			'/src/lib/i18n/locales/fr-CA/translation.json'
		);
		user.set({ id: 'alex', name: 'Alex', role: 'user', profile_image_url: '/user.png' });
		models.set([{ id: 'model', name: 'Test model' }]);
		WEBUI_NAME.set('Custom name');
		const { default: UserMessage } = await server.ssrLoadModule(
			'/src/lib/components/chat/Messages/UserMessage.svelte'
		);
		const { default: ResponseMessage } = await server.ssrLoadModule(
			'/src/lib/components/chat/Messages/ResponseMessage.svelte'
		);
		const { default: MarkdownTokens } = await server.ssrLoadModule(
			'/src/lib/components/chat/Messages/Markdown/MarkdownTokens.svelte'
		);
		const { default: ChannelMessage } = await server.ssrLoadModule(
			'/src/lib/components/channel/Messages/Message.svelte'
		);
		const { default: TermsPage } = await server.ssrLoadModule('/src/routes/en/terms/+page.svelte');
		const { default: ConditionsPage } = await server.ssrLoadModule(
			'/src/routes/fr/conditions/+page.svelte'
		);
		const { default: ErrorPage } = await server.ssrLoadModule('/src/routes/+error.svelte');
		const { default: AuthPage } = await server.ssrLoadModule('/src/routes/auth/+page.svelte');
		const { default: AdminLayout } = await server.ssrLoadModule(
			'/src/routes/(app)/admin/+layout.svelte'
		);
		const { default: WorkspaceLayout } = await server.ssrLoadModule(
			'/src/routes/(app)/workspace/+layout.svelte'
		);

		for (const locale of ['en-GB', 'fr-CA']) {
			const i18n = createInstance();
			await i18n.init({
				lng: locale,
				fallbackLng: 'en-GB',
				resources: { 'fr-CA': { translation: translations } }
			});
			const context = new Map([['i18n', writable(i18n)]]);
			for (const [layout, , sections] of layoutSections) {
				const component = layout === 'admin' ? AdminLayout : WorkspaceLayout;
				const paths = [`/${layout}`, `/${layout}/`, `/${layout}/unknown`];
				for (const [section] of sections) {
					for (const action of ['', '/create', '/edit']) {
						paths.push(`/${layout}/${section}${action}`);
					}
				}
				const localizedPaths = new Set(
					paths.flatMap((path) => [path, localizedRoute(path, locale)])
				);
				for (const pathname of localizedPaths) {
					const layoutContext = new Map<string, unknown>(context);
					layoutContext.set('__svelte__', {
						page: writable({ url: new URL(pathname, 'http://localhost') }),
						navigating: writable(null),
						updated: writable(false)
					});
					rendered.set(
						`${locale}-layout-${pathname}`,
						component.render({}, { context: layoutContext }).head
					);
				}
			}
			rendered.set(`${locale}-terms-title`, TermsPage.render({}, { context }).head);
			rendered.set(`${locale}-conditions-title`, ConditionsPage.render({}, { context }).head);
			const errorContext = new Map<string, unknown>(context);
			errorContext.set('__svelte__', {
				page: writable({ status: 404, error: { message: 'Not found' } }),
				navigating: writable(null),
				updated: writable(false)
			});
			rendered.set(`${locale}-error-title`, ErrorPage.render({}, { context: errorContext }).head);
			const userMessage = { id: 'question', role: 'user', content: 'A question', timestamp: 0 };
			const response = {
				id: 'answer',
				role: 'assistant',
				model: 'model',
				content: 'An answer',
				timestamp: 0,
				done: false
			};
			const history = { messages: { question: userMessage, answer: response } };
			for (const chatBubble of [true, false]) {
				settings.set({ chatBubble });
				rendered.set(
					`${locale}-${chatBubble}`,
					UserMessage.render(
						{
							history,
							messageId: 'question',
							user: { name: 'Alex' },
							siblings: [],
							readOnly: true
						},
						{ context }
					).html
				);
				for (const author of authorCases) {
					settings.set({ chatBubble, showUsername: author.showUsername });
					user.set(
						author.key === 'missing-current'
							? null
							: { id: 'alex', name: 'Alex', role: 'user', profile_image_url: '/user.png' }
					);
					rendered.set(
						`${locale}-${chatBubble}-author-${author.key}`,
						UserMessage.render(
							{
								history: {
									messages: {
										question: {
											...userMessage,
											user: 'messageUser' in author ? author.messageUser : undefined
										}
									}
								},
								messageId: 'question',
								user: 'name' in author ? { name: author.name } : undefined,
								siblings: [],
								readOnly: true
							},
							{ context }
						).html
					);
				}
				user.set({ id: 'alex', name: 'Alex', role: 'user', profile_image_url: '/user.png' });
				settings.set({ chatBubble });
			}
			rendered.set(
				`${locale}-response`,
				ResponseMessage.render(
					{ history, messageId: 'answer', siblings: [], readOnly: true },
					{ context }
				).html
			);
			const reasoningResponse = {
				...response,
				content:
					'<details type="reasoning" done="true">\n<summary>Thought process</summary>\n> hidden reasoning\n</details>\n## Final answer'
			};
			rendered.set(
				`${locale}-reasoning`,
				ResponseMessage.render(
					{
						history: { messages: { answer: reasoningResponse } },
						messageId: 'answer',
						siblings: [],
						readOnly: true
					},
					{ context }
				).html
			);
			rendered.set(
				`${locale}-markdown`,
				MarkdownTokens.render(
					{
						id: 'markdown',
						tokens: marked.lexer(
							'# First\n\n## Second\n\n##### Deep\n\n> # Nested quote\n\n- ## Nested list'
						),
						inChatMessage: true
					},
					{ context }
				).html
			);
			rendered.set(
				`${locale}-standalone-markdown`,
				MarkdownTokens.render(
					{ id: 'standalone', tokens: marked.lexer('# Standalone\n\n## Section') },
					{ context }
				).html
			);
			const headingResponse = { ...response, content: '# Response title\n\n## Response section' };
			rendered.set(
				`${locale}-response-markdown`,
				ResponseMessage.render(
					{
						history: { messages: { answer: headingResponse } },
						messageId: 'answer',
						siblings: [],
						readOnly: true
					},
					{ context }
				).html
			);
			const headingUserMessage = {
				...userMessage,
				content: '# User title\n\n**Bold** [link](https://example.com) 😀'
			};
			rendered.set(
				`${locale}-user-markdown`,
				UserMessage.render(
					{
						history: { messages: { question: headingUserMessage } },
						messageId: 'question',
						user: { name: 'Alex' },
						siblings: [],
						readOnly: true
					},
					{ context }
				).html
			);
			rendered.set(
				`${locale}-channel`,
				ChannelMessage.render(
					{
						message: {
							id: 'channel-message',
							user_id: 'alex',
							user: { name: 'Alex' },
							content: '**Channel** [message](https://example.com)\n\n# Channel title'
						},
						showUserProfile: false
					},
					{ context }
				).html
			);
			for (const [mode, features, onboarding] of [
				['signin', { auth: true }, false],
				['ldap', { auth: true, enable_ldap: true }, false],
				['onboarding', { auth: true }, true],
				['trusted', { auth: true, auth_trusted_header: true }, false],
				['auth-disabled', { auth: false }, false]
			] as const) {
				config.set({ features, onboarding });
				rendered.set(`${locale}-auth-${mode}`, AuthPage.render({}, { context: errorContext }).head);
			}
		}
	} finally {
		try {
			restoreStores?.();
		} finally {
			await server.close();
		}
	}
});

for (const locale of ['en-GB', 'fr-CA']) {
	for (const chatBubble of [true, false]) {
		test(`user messages have a navigable heading in ${locale}, bubbles ${chatBubble}`, async ({
			page
		}) => {
			await page.setContent(rendered.get(`${locale}-${chatBubble}`)!);
			await expect(page.getByRole('heading', { level: 2 })).toHaveText(
				`${locale === 'fr-CA' ? 'Vous' : 'You'}: A question`
			);
		});

		test(`user author names match visible labels in ${locale}, bubbles ${chatBubble}`, async ({
			page
		}) => {
			const you = locale === 'fr-CA' ? 'Vous' : 'You';
			for (const author of authorCases) {
				const expected =
					author.key === 'delegated' ? `${you} model-agent` : 'name' in author ? author.name : you;
				await page.setContent(rendered.get(`${locale}-${chatBubble}-author-${author.key}`)!);
				await expect(page.getByRole('heading', { level: 2 })).toHaveText(`${expected}: A question`);
				if (!chatBubble) {
					await expect(page.locator('.user-message .font-semibold').first()).toHaveText(expected);
				}
			}
		});
	}

	test(`layout document titles use translated sections without duplicate suffixes in ${locale}`, async ({
		page
	}) => {
		const translate = (key: keyof typeof fr) => (locale === 'fr-CA' ? fr[key] || key : key);
		for (const [layout, fallback, sections] of layoutSections) {
			for (const path of [`/${layout}`, `/${layout}/`, `/${layout}/unknown`]) {
				for (const pathname of new Set([path, localizedRoute(path, locale)])) {
					await page.setContent(rendered.get(`${locale}-layout-${pathname}`)!);
					await expect(page).toHaveTitle(`${translate(fallback)} | Custom name`);
				}
			}
			for (const [section, label] of sections) {
				for (const action of ['', 'create', 'edit']) {
					const suffix = action ? `/${action}` : '';
					const prefix =
						action === 'create'
							? `${translate('Create')} - `
							: action === 'edit'
								? `${translate('Edit')} - `
								: '';
					const path = `/${layout}/${section}${suffix}`;
					for (const pathname of new Set([path, localizedRoute(path, locale)])) {
						await page.setContent(rendered.get(`${locale}-layout-${pathname}`)!);
						await expect(page).toHaveTitle(
							`${prefix}${translate(label)} - ${translate(fallback)} | Custom name`
						);
					}
				}
			}
		}
	});

	test(`assistant messages and Markdown headings are semantic in ${locale}`, async ({
		page,
		browserName
	}) => {
		await page.setContent(
			`${rendered.get(`${locale}-response`)}${rendered.get(`${locale}-markdown`)}`
		);
		await expect(
			page.getByRole('heading', { level: 2, name: 'Test model: An answer' })
		).toHaveCount(1);
		const levels = [
			['First', 3],
			['Second', 4],
			['Deep', 6],
			['Nested quote', 3],
			['Nested list', 4]
		] as const;
		for (const [name, level] of levels) {
			await expect(page.getByRole('heading', { name, exact: true })).toHaveAttribute(
				'aria-level',
				String(level)
			);
		}
		await expect(page.locator('h1', { hasText: 'First' })).toHaveCount(1);
		await expect(page.locator('h2', { hasText: 'Second' })).toHaveCount(1);
		// Playwright's level locator uses the native h1-h6 tag rather than aria-level.
		if (browserName === 'chromium') {
			const session = await page.context().newCDPSession(page);
			const tree = await session.send('Accessibility.getFullAXTree');
			for (const [name, level] of levels) {
				const heading = tree.nodes.find(
					(node) => node.role?.value === 'heading' && node.name?.value === name
				);
				expect(
					heading?.properties?.find((property) => property.name === 'level')?.value?.value
				).toBe(level);
			}
			await session.detach();
		}
	});

	test(`response content uses message heading levels in ${locale}`, async ({ page }) => {
		await page.setContent(rendered.get(`${locale}-response-markdown`)!);
		await expect(
			page.getByRole('heading', { name: 'Response title', exact: true })
		).toHaveAttribute('aria-level', '3');
		await expect(
			page.getByRole('heading', { name: 'Response section', exact: true })
		).toHaveAttribute('aria-level', '4');
	});

	test(`user content uses message heading levels in ${locale}`, async ({ page }) => {
		await page.setContent(rendered.get(`${locale}-user-markdown`)!);
		await expect(
			page.getByRole('heading', {
				level: 2,
				name: `${locale === 'fr-CA' ? 'Vous' : 'You'}: User title Bold link 😀`
			})
		).toHaveCount(1);
		await expect(page.getByRole('heading', { name: 'User title', exact: true })).toHaveAttribute(
			'aria-level',
			'3'
		);
	});

	test(`standalone Markdown retains its heading levels in ${locale}`, async ({ page }) => {
		await page.setContent(rendered.get(`${locale}-standalone-markdown`)!);
		await expect(page.getByRole('heading', { level: 1, name: 'Standalone' })).toHaveCount(1);
		await expect(page.getByRole('heading', { level: 2, name: 'Section' })).toHaveCount(1);
	});

	test(`response heading excludes collapsed reasoning in ${locale}`, async ({ page }) => {
		await page.setContent(rendered.get(`${locale}-reasoning`)!);
		await expect(
			page.getByRole('heading', { level: 2, name: 'Test model: Final answer' })
		).toHaveCount(1);
	});

	test(`channel messages identify the author when the profile is hidden in ${locale}`, async ({
		page
	}) => {
		await page.setContent(rendered.get(`${locale}-channel`)!);
		await expect(
			page.getByRole('heading', { level: 2, name: 'Alex: Channel message Channel title' })
		).toHaveCount(1);
		await expect(page.getByRole('heading', { name: 'Channel title', exact: true })).toHaveAttribute(
			'aria-level',
			'3'
		);
	});

	test(`page titles use the configured product name in ${locale}`, async ({ page }) => {
		for (const [key, title] of [
			['terms-title', 'Terms of Use | Custom name'],
			['conditions-title', "Conditions d'utilisation | Custom name"],
			['error-title', 'Error 404 / Erreur 404 | Custom name']
		]) {
			await page.setContent(rendered.get(`${locale}-${key}`)!);
			await expect(page).toHaveTitle(title);
		}
	});

	test(`auth titles reflect each sign-in mode in ${locale}`, async ({ page }) => {
		const fr = locale === 'fr-CA';
		for (const [mode, heading] of [
			['signin', fr ? 'Se connecter à Custom name' : 'Sign in to Custom name'],
			['ldap', fr ? 'Se connecter à Custom name avec LDAP' : 'Sign in to Custom name with LDAP'],
			['onboarding', fr ? 'Commencer avec Custom name' : 'Get started with Custom name'],
			['trusted', fr ? 'Connexion à Custom name' : 'Signing in to Custom name'],
			['auth-disabled', fr ? 'Connexion à Custom name' : 'Signing in to Custom name']
		]) {
			await page.setContent(rendered.get(`${locale}-auth-${mode}`)!);
			await expect(page).toHaveTitle(`${heading} | Custom name`);
		}
	});
}
