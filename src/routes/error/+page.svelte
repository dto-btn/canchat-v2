<script lang="ts">
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';

	import { getBackendConfig } from '$lib/apis';
	import BilingualErrorCard, {
		actionClass,
		buildCopy,
		refreshWithoutCacheTip,
		tip
	} from '$lib/components/common/BilingualErrorCard.svelte';
	import ArrowPath from '$lib/components/icons/ArrowPath.svelte';
	import { config } from '$lib/stores';
	import { getI18n } from '$lib/utils/context';

	const i18n = getI18n();

	$: copy = buildCopy($i18n, (t) => ({
		heading: t('Service unavailable'),
		supportHeading: t('CANChat Support'),
		title: t('CANChat isn’t available right now'),
		message: t('We couldn’t connect to CANChat. Check your internet connection, then try again.'),
		checkAgain: t('Check again'),
		checking: t('Checking…'),
		stillUnavailable: t('We still can’t connect. Wait a minute, then try again.'),
		tipsSummary: t('Still seeing this message?'),
		tips: [
			tip(t('Make sure your device is connected to the internet.')),
			tip(t('Wait a minute, then select “Check again”.')),
			refreshWithoutCacheTip(t)
		],
		supportMessage: t(
			'If you email us, mention “Service unavailable” and the approximate time. Don’t include any chat content.'
		)
	}));

	// Keep the spinner up long enough to be seen, even when the check fails instantly.
	const MIN_CHECK_DURATION_MS = 600;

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

{#if loaded}
	<BilingualErrorCard {copy}>
		<!-- Inline icon rather than the logo, which is served by the backend this page can't reach. -->
		<svg
			slot="icon"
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

		<svelte:fragment slot="action" let:column>
			<button
				type="button"
				class="{actionClass} aria-disabled:cursor-progress aria-disabled:opacity-80"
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
		</svelte:fragment>
	</BilingualErrorCard>
{/if}
