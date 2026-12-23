<script context="module" lang="ts">
	import type { i18n as i18nType, TFunction } from 'i18next';

	// A key shown as a symbol carries the name screen readers should say,
	// e.g. { glyph: '⌘', label: 'Command' }. Plain-text keys are read as written.
	export type ErrorKey = string | { glyph: string; label: string };

	// A tip is a run of segments: plain text, or a keyboard shortcut rendered as <kbd> keys.
	export type TipSegment = { type: 'text'; text: string } | { type: 'keys'; keys: ErrorKey[] };

	export type ErrorTip = TipSegment[];

	export type ErrorCopy = {
		lang: string;
		heading: string;
		supportHeading: string;
		title: string;
		message: string;
		tipsSummary: string;
		tips: ErrorTip[];
		supportMessage: string;
	};

	// Both columns show whatever the user's locale, so each reads from its own catalogue.
	// English comes first: its text is the translation keys, so it never needs its catalogue.
	const columns = [
		{ lang: 'en', locale: 'en-GB' },
		{ lang: 'fr', locale: 'fr-CA' }
	];

	const hasCatalogue = (i18n: i18nType, locale: string) =>
		i18n.hasResourceBundle(locale, 'translation');

	// Builds one copy entry per column, translated with that column's fixed locale. A column whose
	// catalogue hasn't loaded is left out rather than shown in English under its own lang; it
	// appears once the catalogue loads, because the i18n store updates and the page rebuilds copy.
	export const buildCopy = <C extends Omit<ErrorCopy, 'lang'>>(
		i18n: i18nType,
		build: (t: TFunction) => C
	): (C & { lang: string })[] =>
		columns
			.filter(({ locale }, index) => index === 0 || hasCatalogue(i18n, locale))
			.map(({ lang, locale }) => ({ ...build(i18n.getFixedT(locale)), lang }));

	// Splits a translated sentence at its {{placeholders}} and puts the matching shortcut in each,
	// so translators see the whole sentence rather than fragments. Spaces inside the braces are
	// allowed, as i18next allows them. A placeholder with no shortcut is dropped with a warning,
	// which usually means a catalogue renamed it.
	export const tip = (text: string, shortcuts: Record<string, ErrorKey[]> = {}): ErrorTip =>
		text.split(/\{\{\s*(\w+)\s*\}\}/).flatMap((part, index): TipSegment[] => {
			if (index % 2 === 0) return part ? [{ type: 'text', text: part }] : [];

			const keys = shortcuts[part];
			if (!keys) {
				console.warn(`tip(): no shortcut for {{${part}}} in "${text}"`);
				return [];
			}
			return [{ type: 'keys', keys }];
		});

	export const refreshWithoutCacheTip = (t: TFunction) =>
		tip(
			t(
				'In Edge or Chrome, you can refresh without using the cache: press {{windowsKeys}} on Windows or {{macKeys}} on Mac.'
			),
			{
				windowsKeys: ['Ctrl', t('Shift'), 'R'],
				macKeys: [{ glyph: '⌘', label: t('Command') }, t('Shift'), 'R']
			}
		);

	export const focusRing =
		'outline-none focus-visible:ring-2 focus-visible:ring-gray-900 focus-visible:ring-offset-2 focus-visible:ring-offset-white dark:focus-visible:ring-gray-100 dark:focus-visible:ring-offset-gray-900';

	export const actionClass = `inline-flex items-center gap-2 rounded-full bg-black px-5 py-2.5 text-sm font-medium text-white transition hover:bg-gray-900 dark:bg-white dark:text-black dark:hover:bg-gray-100 ${focusRing}`;
</script>

<script lang="ts" generics="T extends ErrorCopy">
	import { onMount } from 'svelte';

	import ChevronRight from '$lib/components/icons/ChevronRight.svelte';
	import { TERMS_SUPPORT_EMAIL } from '$lib/constants';
	import { WEBUI_NAME } from '$lib/stores';
	import { getI18n } from '$lib/utils/context';

	// One entry per language, shown side by side, built with buildCopy. Pages can add their
	// own fields, which the action slot receives as `column`.
	// eslint-disable-next-line no-undef -- T is declared by the generics attribute above
	export let copy: T[];

	const i18n = getI18n();

	// Only the user's own locale is loaded up front. Briefly wait for the other catalogue so both
	// columns appear together. The catalogues come from the same server that may be down, so stop
	// waiting after a short time: a blank error page would be worse than one column.
	const CATALOGUE_WAIT_MS = 1500;

	let loadSettled = false;
	onMount(() => {
		let timer: ReturnType<typeof setTimeout> | undefined;
		Promise.race([
			$i18n.loadLanguages(columns.map(({ locale }) => locale)),
			new Promise((resolve) => (timer = setTimeout(resolve, CATALOGUE_WAIT_MS)))
		])
			.catch(() => {})
			.finally(() => {
				clearTimeout(timer);
				loadSettled = true;
			});
	});
	$: ready = loadSettled || columns.every(({ locale }) => hasCatalogue($i18n, locale));

	// Lets the address wrap after the @ on narrow screens, not mid-word.
	const [emailUser, emailDomain] = TERMS_SUPPORT_EMAIL.split('@');
</script>

<svelte:head>
	<title>{copy.map((column) => column.heading).join(' / ')} | {$WEBUI_NAME}</title>
</svelte:head>

<!--
	Slots:
	- icon: the header icon, decorative.
	- action (let:column): the column's main action, plus anything shown right below it.
-->
{#if ready}
	<main
		class="min-h-[100dvh] w-full bg-gray-50 dark:bg-gray-950 font-primary flex items-center justify-center px-4 py-8 sm:py-12"
	>
		<div
			class="error-card w-full max-w-4xl overflow-hidden rounded-3xl border border-gray-100 bg-white shadow-sm dark:border-gray-850 dark:bg-gray-900"
		>
			<header
				class="flex items-center gap-4 border-b border-gray-100 px-6 py-5 sm:px-8 dark:border-gray-850"
			>
				<div class="relative size-11 shrink-0" aria-hidden="true">
					<span
						class="absolute inset-0 rounded-full bg-gray-200 dark:bg-gray-700 animate-ping [animation-iteration-count:3] motion-reduce:animate-none"
					></span>
					<span
						class="relative flex size-11 items-center justify-center rounded-full bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-200"
					>
						<slot name="icon" />
					</span>
				</div>

				<div>
					<p class="text-sm font-semibold text-gray-600 dark:text-gray-400">{$WEBUI_NAME}</p>
					<h1 class="text-lg font-medium text-gray-900 dark:text-gray-100">
						{#each copy as column, index}
							{#if index > 0}{' / '}{/if}<span lang={column.lang}>{column.heading}</span>
						{/each}
					</h1>
				</div>
			</header>

			<div
				class="grid {copy.length > 1
					? 'md:grid-cols-2'
					: ''} divide-y md:divide-y-0 md:divide-x divide-gray-100 dark:divide-gray-850"
			>
				{#each copy as column (column.lang)}
					<section
						lang={column.lang}
						aria-labelledby="error-title-{column.lang}"
						class="px-6 py-7 sm:px-8 sm:py-8 text-sm sm:text-base text-gray-700 dark:text-gray-300"
					>
						<h2
							id="error-title-{column.lang}"
							class="text-xl sm:text-2xl font-semibold text-gray-900 dark:text-gray-100"
						>
							{column.title}
						</h2>

						<p class="mt-3">{column.message}</p>

						<div class="mt-6">
							<slot name="action" {column} />
						</div>

						<details class="group mt-3">
							<summary
								class="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-md text-sm font-medium text-gray-900 hover:underline dark:text-gray-100 [&::-webkit-details-marker]:hidden {focusRing}"
							>
								<span aria-hidden="true">
									<ChevronRight
										className="size-4 transition-transform group-open:rotate-90 motion-reduce:transition-none"
										strokeWidth="2"
									/>
								</span>
								{column.tipsSummary}
							</summary>

							<ul
								class="mt-3 list-disc space-y-2 pl-5 marker:text-gray-400 dark:marker:text-gray-600"
							>
								{#each column.tips as tip}
									<li>
										{#each tip as segment}
											{#if segment.type === 'keys'}
												<span class="whitespace-nowrap">
													{#each segment.keys as key, keyIndex}
														{#if keyIndex > 0}<span aria-hidden="true"> + </span>{/if}
														<kbd
															class="rounded-md border border-gray-200 bg-gray-50 px-1.5 py-0.5 font-sans text-xs font-semibold text-gray-900 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-100"
														>
															{#if typeof key === 'string'}
																{key}
															{:else}
																<span aria-hidden="true">{key.glyph}</span><span class="sr-only"
																	>{key.label}</span
																>
															{/if}
														</kbd>
													{/each}
												</span>
											{:else}
												{segment.text}
											{/if}
										{/each}
									</li>
								{/each}
							</ul>
						</details>
					</section>
				{/each}
			</div>

			<footer
				class="border-t border-gray-100 bg-gray-50 px-6 py-6 text-sm text-gray-700 sm:px-8 dark:border-gray-850 dark:bg-gray-850 dark:text-gray-300"
			>
				<h2 class="font-semibold text-gray-900 dark:text-gray-100">
					{#each copy as column, index}
						{#if index > 0}{' / '}{/if}<span lang={column.lang}>{column.supportHeading}</span>
					{/each}
				</h2>
				{#each copy as column}
					<p lang={column.lang} class="mt-1.5">{column.supportMessage}</p>
				{/each}
				<a
					href="mailto:{TERMS_SUPPORT_EMAIL}"
					class="mt-3 inline-block break-words rounded-sm font-medium text-gray-900 underline underline-offset-2 hover:no-underline dark:text-gray-100 {focusRing}"
					>{emailUser}@<wbr />{emailDomain}</a
				>
			</footer>
		</div>
	</main>
{/if}

<style>
	.error-card {
		animation: error-card-enter 320ms ease-out both;
	}

	@keyframes error-card-enter {
		from {
			opacity: 0;
			transform: translateY(8px);
		}
	}

	@media (prefers-reduced-motion: reduce) {
		.error-card {
			animation: none;
		}
	}
</style>
