<script lang="ts">
	import { goto } from '$app/navigation';
	import { onMount } from 'svelte';

	import { getBackendConfig } from '$lib/apis';
	import BilingualErrorCard, {
		actionClass,
		type ErrorCopy
	} from '$lib/components/common/BilingualErrorCard.svelte';
	import ArrowPath from '$lib/components/icons/ArrowPath.svelte';
	import { config } from '$lib/stores';

	// Both languages are shown side by side, so the text is kept here rather than in i18n.
	const copy: (ErrorCopy & { checkAgain: string; checking: string; stillUnavailable: string })[] = [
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
			tips: [
				[{ type: 'text', text: 'Make sure your device is connected to the internet.' }],
				[{ type: 'text', text: 'Wait a minute, then select “Check again”.' }],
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
			supportMessage:
				'If you email us, mention “Service unavailable” and the approximate time. Don’t include any chat content.'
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
			tips: [
				[{ type: 'text', text: 'Assurez-vous que votre appareil est connecté à Internet.' }],
				[
					{
						type: 'text',
						text: 'Attendez une minute, puis sélectionnez «\u00a0Vérifier à nouveau\u00a0».'
					}
				],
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
			supportMessage:
				'Si vous nous écrivez, mentionnez «\u00a0Service non disponible\u00a0» et l’heure approximative. N’incluez pas le contenu de votre conversation.'
		}
	];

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
