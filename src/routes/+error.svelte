<script lang="ts">
	import { page } from '$app/stores';

	import BilingualErrorCard, {
		actionClass,
		type ErrorCopy
	} from '$lib/components/common/BilingualErrorCard.svelte';
	import ArrowPath from '$lib/components/icons/ArrowPath.svelte';
	import ExclamationCircle from '$lib/components/icons/ExclamationCircle.svelte';
	import MagnifyingGlass from '$lib/components/icons/MagnifyingGlass.svelte';

	// Both languages are shown side by side, so the text is kept here rather than in i18n.
	// In tips, an array is a keyboard shortcut rendered as <kbd> keys.
	const getCopy = (status: number): (ErrorCopy & { action: string })[] => {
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
								[{ glyph: '⌘', label: 'Command' }, 'Shift', 'R'],
								' on Mac.'
							]
						],
				supportMessage: `If you email us, include error ${status} and the approximate time. Don’t include any chat content.`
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
				tips: notFound
					? [
							['Vérifiez que l’adresse Web ne contient pas de fautes de frappe.'],
							['Si vous avez suivi un lien ou un favori, il est peut-être périmé.']
						]
					: [
							['Attendez une minute, puis réessayez.'],
							[
								'Dans Edge ou Chrome, vous pouvez actualiser la page sans utiliser le cache\u00a0: appuyez sur ',
								['Ctrl', 'Maj', 'R'],
								' sous Windows ou sur ',
								[{ glyph: '⌘', label: 'Commande' }, 'Maj', 'R'],
								' sur Mac.'
							]
						],
				supportMessage: `Si vous nous écrivez, indiquez le code d’erreur ${status} et l’heure approximative. N’incluez pas le contenu de votre conversation.`
			}
		];
	};

	$: notFound = $page.status === 404;
	$: copy = getCopy($page.status);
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
