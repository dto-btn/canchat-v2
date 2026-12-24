<script lang="ts">
	import { page } from '$app/stores';

	import BilingualErrorCard, {
		actionClass,
		buildCopy,
		refreshWithoutCacheTip,
		tip
	} from '$lib/components/common/BilingualErrorCard.svelte';
	import ArrowPath from '$lib/components/icons/ArrowPath.svelte';
	import ExclamationCircle from '$lib/components/icons/ExclamationCircle.svelte';
	import MagnifyingGlass from '$lib/components/icons/MagnifyingGlass.svelte';
	import { getI18n } from '$lib/utils/context';

	const i18n = getI18n();

	$: status = $page.status;
	$: notFound = status === 404;
	$: copy = buildCopy($i18n, (t) => ({
		heading: t('Error {{status}}', { status }),
		supportHeading: t('CANChat Support'),
		title: notFound ? t('We can’t find that page') : t('This page isn’t available right now'),
		message: notFound
			? t('The page may have moved, or the web address may be wrong.')
			: t('The problem may be temporary. Try refreshing the page.'),
		action: notFound ? t('Go to the home page') : t('Refresh page'),
		tipsSummary: t('Still seeing this message?'),
		tips: notFound
			? [
					tip(t('Check the web address for typos.')),
					tip(t('If you followed a link or bookmark, it may be out of date.'))
				]
			: [tip(t('Wait a minute and try again.')), refreshWithoutCacheTip(t)],
		supportMessage: t(
			'If you email us, include error {{status}} and the approximate time. Don’t include any chat content.',
			{ status }
		)
	}));
</script>

<BilingualErrorCard {copy}>
	<svelte:fragment slot="icon">
		{#if notFound}
			<MagnifyingGlass className="size-6" strokeWidth="1.6" />
		{:else}
			<ExclamationCircle className="size-6" strokeWidth="1.6" />
		{/if}
	</svelte:fragment>

	<!-- mb-3 keeps the same gap above the tips as on the service unavailable page. -->
	<svelte:fragment slot="action" let:column>
		{#if notFound}
			<a href="/" class="{actionClass} mb-3">{column.action}</a>
		{:else}
			<button type="button" class="{actionClass} mb-3" on:click={() => location.reload()}>
				<span aria-hidden="true"><ArrowPath className="size-4" strokeWidth="2" /></span>
				{column.action}
			</button>
		{/if}
	</svelte:fragment>
</BilingualErrorCard>
