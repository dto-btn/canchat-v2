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
							[{ type: 'text', text: 'Check the web address for typos.' }],
							[{ type: 'text', text: 'If you followed a link or bookmark, it may be out of date.' }]
						]
					: [
							[{ type: 'text', text: 'Wait a minute and try again.' }],
							[
								{
									type: 'text',
									text: 'In Edge or Chrome, you can refresh without using the cache: press '
								},
								{ type: 'keys', keys: ['Ctrl', 'Shift', 'R'] },
								{ type: 'text', text: ' on Windows or ' },
								{ type: 'keys', keys: [{ glyph: '⌘', label: 'Command' }, 'Shift', 'R'] },
								{ type: 'text', text: ' on Mac.' }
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
							[
								{
									type: 'text',
									text: 'Vérifiez que l’adresse Web ne contient pas de fautes de frappe.'
								}
							],
							[
								{
									type: 'text',
									text: 'Si vous avez suivi un lien ou un favori, il est peut-être périmé.'
								}
							]
						]
					: [
							[{ type: 'text', text: 'Attendez une minute, puis réessayez.' }],
							[
								{
									type: 'text',
									text: 'Dans Edge ou Chrome, vous pouvez actualiser la page sans utiliser le cache\u00a0: appuyez sur '
								},
								{ type: 'keys', keys: ['Ctrl', 'Maj', 'R'] },
								{ type: 'text', text: ' sous Windows ou sur ' },
								{ type: 'keys', keys: [{ glyph: '⌘', label: 'Commande' }, 'Maj', 'R'] },
								{ type: 'text', text: ' sur Mac.' }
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
