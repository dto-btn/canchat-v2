<script lang="ts">
	import { page } from '$app/stores';

	import ArrowPath from '$lib/components/icons/ArrowPath.svelte';
	import ChevronRight from '$lib/components/icons/ChevronRight.svelte';
	import ExclamationCircle from '$lib/components/icons/ExclamationCircle.svelte';
	import MagnifyingGlass from '$lib/components/icons/MagnifyingGlass.svelte';
	import { TERMS_SUPPORT_EMAIL } from '$lib/constants';

	// Both languages are shown side by side, so the text is kept here rather than in i18n.
	// In tips, an array is a keyboard shortcut rendered as <kbd> keys.
	const getCopy = (status: number) => {
		const notFound = status === 404;

		return [
			{
				lang: 'en',
				heading: `Error ${status}`,
				supportHeading: 'CANChat Support',
				title: notFound ? 'We can’t find that page' : 'This page isn’t available right now',
				message: notFound
					? 'The page may have moved, or the web address may be wrong.'
					: 'The problem may be temporary. Try refreshing the page.',
				action: notFound ? 'Go to the home page' : 'Refresh page',
				tipsSummary: 'Still seeing this message?',
				commandKey: 'Command',
				tips: notFound
					? [
							['Check the web address for typos.'],
							['If you followed a link or bookmark, it may be out of date.']
						]
					: [
							['Wait a minute and try again.'],
							[
								'In Edge or Chrome, you can refresh without using the cache: press ',
								['Ctrl', 'Shift', 'R'],
								' on Windows or ',
								['⌘', 'Shift', 'R'],
								' on Mac.'
							]
						],
				supportMessage: `If you email us, include error ${status} and the approximate time. No chat content is needed.`
			},
			{
				lang: 'fr',
				heading: `Erreur ${status}`,
				supportHeading: 'Assistance CANChat',
				title: notFound
					? 'Nous ne trouvons pas cette page'
					: 'Cette page n’est pas accessible pour le moment',
				message: notFound
					? 'La page a peut-être été déplacée, ou l’adresse Web est peut-être incorrecte.'
					: 'Le problème est peut-être temporaire. Essayez d’actualiser la page.',
				action: notFound ? 'Aller à la page d’accueil' : 'Actualiser la page',
				tipsSummary: 'Ce message s’affiche toujours?',
				commandKey: 'Commande',
				tips: notFound
					? [
							['Vérifiez que l’adresse Web ne contient pas de fautes de frappe.'],
							['Si vous avez suivi un lien ou un favori, il est peut-être périmé.']
						]
					: [
							['Attendez une minute, puis réessayez.'],
							[
								'Dans Edge ou Chrome, vous pouvez actualiser la page sans utiliser le cache : appuyez sur ',
								['Ctrl', 'Maj', 'R'],
								' sous Windows ou sur ',
								['⌘', 'Maj', 'R'],
								' sur Mac.'
							]
						],
				supportMessage: `Si vous nous écrivez, indiquez le code d’erreur ${status} et l’heure approximative. N’incluez pas le contenu de votre conversation.`
			}
		];
	};

	$: notFound = $page.status === 404;
	$: copy = getCopy($page.status);

	const focusRing =
		'outline-none focus-visible:ring-2 focus-visible:ring-gray-900 focus-visible:ring-offset-2 focus-visible:ring-offset-white dark:focus-visible:ring-gray-100 dark:focus-visible:ring-offset-gray-900';
	const actionClass = `mt-6 inline-flex items-center gap-2 rounded-full bg-black px-5 py-2.5 text-sm font-medium text-white transition hover:bg-gray-900 dark:bg-white dark:text-black dark:hover:bg-gray-100 ${focusRing}`;
</script>

<svelte:head>
	<title>{copy.map((column) => column.heading).join(' / ')} | CANChat</title>
</svelte:head>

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
					{#if notFound}
						<MagnifyingGlass className="size-6" strokeWidth="1.6" />
					{:else}
						<ExclamationCircle className="size-6" strokeWidth="1.6" />
					{/if}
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

					{#if notFound}
						<a href="/" class={actionClass}>{column.action}</a>
					{:else}
						<button type="button" class={actionClass} on:click={() => location.reload()}>
							<span aria-hidden="true"><ArrowPath className="size-4" strokeWidth="2" /></span>
							{column.action}
						</button>
					{/if}

					<details class="group mt-6">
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
