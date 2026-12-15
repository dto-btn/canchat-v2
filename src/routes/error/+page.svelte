<script lang="ts">
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';

	import { getBackendConfig } from '$lib/apis';
	import ArrowPath from '$lib/components/icons/ArrowPath.svelte';
	import ChevronRight from '$lib/components/icons/ChevronRight.svelte';
	import { TERMS_SUPPORT_EMAIL } from '$lib/constants';
	import { config } from '$lib/stores';

	// Both languages are shown side by side, so the text is kept here rather than in i18n.
	// In tips, an array is a keyboard shortcut rendered as <kbd> keys.
	const copy = [
		{
			lang: 'en',
			heading: 'Service unavailable',
			supportHeading: 'CANChat Support',
			title: 'CANChat isn’t available right now',
			message: 'We couldn’t connect to CANChat. Check your internet connection, then try again.',
			checkAgain: 'Check again',
			checking: 'Checking…',
			stillUnavailable: 'We still can’t connect. Wait a minute, then try again.',
			tipsSummary: 'Still seeing this message?',
			commandKey: 'Command',
			tips: [
				['Make sure your device is connected to the internet.'],
				['Wait a minute, then select “Check again”.'],
				[
					'In Edge or Chrome, you can refresh without using the cache: press ',
					['Ctrl', 'Shift', 'R'],
					' on Windows or ',
					['⌘', 'Shift', 'R'],
					' on Mac.'
				]
			],
			supportMessage:
				'If you email us, mention “Service unavailable” and the approximate time. No chat content is needed.'
		},
		{
			lang: 'fr',
			heading: 'Service non disponible',
			supportHeading: 'Assistance CANChat',
			title: 'CANChat n’est pas accessible pour le moment',
			message:
				'Nous n’avons pas pu nous connecter à CANChat. Vérifiez votre connexion Internet, puis réessayez.',
			checkAgain: 'Vérifier à nouveau',
			checking: 'Vérification…',
			stillUnavailable:
				'La connexion est toujours impossible. Attendez une minute, puis réessayez.',
			tipsSummary: 'Ce message s’affiche toujours?',
			commandKey: 'Commande',
			tips: [
				['Assurez-vous que votre appareil est connecté à Internet.'],
				['Attendez une minute, puis sélectionnez «\u00a0Vérifier à nouveau\u00a0».'],
				[
					'Dans Edge ou Chrome, vous pouvez actualiser la page sans utiliser le cache\u00a0: appuyez sur ',
					['Ctrl', 'Maj', 'R'],
					' sous Windows ou sur ',
					['⌘', 'Maj', 'R'],
					' sur Mac.'
				]
			],
			supportMessage:
				'Si vous nous écrivez, mentionnez «\u00a0Service non disponible\u00a0» et l’heure approximative. N’incluez pas le contenu de votre conversation.'
		}
	];

	// Keep the spinner up long enough to be seen, even when the check fails instantly.
	const MIN_CHECK_DURATION_MS = 600;

	const focusRing =
		'outline-none focus-visible:ring-2 focus-visible:ring-gray-900 focus-visible:ring-offset-2 focus-visible:ring-offset-white dark:focus-visible:ring-gray-100 dark:focus-visible:ring-offset-gray-900';

	let loaded = false;
	let checking = false;
	let stillUnavailable = false;

	onMount(async () => {
		if ($config) {
			await goto('/');
		}

		loaded = true;
	});

	const checkAgain = async () => {
		if (checking) return;

		checking = true;
		// Clear first so the live region announces the message again if this check also fails.
		stillUnavailable = false;

		const [backendConfig] = await Promise.all([
			getBackendConfig().catch(() => null),
			new Promise((resolve) => setTimeout(resolve, MIN_CHECK_DURATION_MS))
		]);

		if (backendConfig) {
			location.href = '/';
			return;
		}

		checking = false;
		stillUnavailable = true;
	};
</script>

<svelte:head>
	<title>{copy.map((column) => column.heading).join(' / ')} | CANChat</title>
</svelte:head>

{#if loaded}
	<main
		class="min-h-[100dvh] w-full bg-gray-50 dark:bg-gray-950 font-primary flex items-center justify-center px-4 py-8 sm:py-12"
	>
		<div
			class="error-card w-full max-w-4xl overflow-hidden rounded-3xl border border-gray-100 bg-white shadow-sm dark:border-gray-850 dark:bg-gray-900"
		>
			<header
				class="flex items-center gap-4 border-b border-gray-100 px-6 py-5 sm:px-8 dark:border-gray-850"
			>
				<!-- Inline icon rather than the logo, which is served by the backend this page can't reach. -->
				<div class="relative size-11 shrink-0" aria-hidden="true">
					<span
						class="absolute inset-0 rounded-full bg-gray-200 dark:bg-gray-700 animate-ping [animation-iteration-count:3] motion-reduce:animate-none"
					></span>
					<span
						class="relative flex size-11 items-center justify-center rounded-full bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-200"
					>
						<svg
							xmlns="http://www.w3.org/2000/svg"
							viewBox="0 0 24 24"
							fill="none"
							stroke="currentColor"
							stroke-width="1.6"
							stroke-linecap="round"
							class="size-6"
						>
							<path
								d="M7.5 18.5h9.75a3.75 3.75 0 0 0 .52-7.46A5.25 5.25 0 0 0 7.66 9.1 4.5 4.5 0 0 0 7.5 18.5Z"
							/>
							<path d="M3 3l18 18" />
						</svg>
					</span>
				</div>

				<div>
					<p class="text-sm font-semibold text-gray-600 dark:text-gray-400">CANChat</p>
					<h1 class="text-lg font-medium text-gray-900 dark:text-gray-100">
						{#each copy as column, index}
							{#if index > 0}{' / '}{/if}<span lang={column.lang}>{column.heading}</span>
						{/each}
					</h1>
				</div>
			</header>

			<div
				class="grid md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-gray-100 dark:divide-gray-850"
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

						<button
							type="button"
							class="mt-6 inline-flex items-center gap-2 rounded-full bg-black px-5 py-2.5 text-sm font-medium text-white transition hover:bg-gray-900 aria-disabled:cursor-progress aria-disabled:opacity-80 dark:bg-white dark:text-black dark:hover:bg-gray-100 {focusRing}"
							aria-disabled={checking ? 'true' : undefined}
							on:click={checkAgain}
						>
							{#if checking}
								<svg
									class="size-4 animate-spin motion-reduce:animate-none"
									viewBox="0 0 24 24"
									fill="none"
									stroke="currentColor"
									stroke-width="3"
									aria-hidden="true"
								>
									<circle cx="12" cy="12" r="9" opacity="0.25" />
									<path d="M21 12a9 9 0 0 0-9-9" stroke-linecap="round" />
								</svg>
								{column.checking}
							{:else}
								<span aria-hidden="true"><ArrowPath className="size-4" strokeWidth="2" /></span>
								{column.checkAgain}
							{/if}
						</button>

						<p role="status" class="mt-3 min-h-5 text-sm">
							{#if stillUnavailable}{column.stillUnavailable}{/if}
						</p>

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
											{#if Array.isArray(segment)}
												<span class="whitespace-nowrap">
													{#each segment as key, keyIndex}
														{#if keyIndex > 0}<span aria-hidden="true"> + </span>{/if}
														<kbd
															class="rounded-md border border-gray-200 bg-gray-50 px-1.5 py-0.5 font-sans text-xs font-semibold text-gray-900 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-100"
														>
															{#if key === '⌘'}
																<span aria-hidden="true">⌘</span><span class="sr-only"
																	>{column.commandKey}</span
																>
															{:else}
																{key}
															{/if}
														</kbd>
													{/each}
												</span>
											{:else}
												{segment}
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
					class="mt-3 inline-block break-all rounded-sm font-medium text-gray-900 underline underline-offset-2 hover:no-underline dark:text-gray-100 {focusRing}"
				>
					{TERMS_SUPPORT_EMAIL}
				</a>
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
