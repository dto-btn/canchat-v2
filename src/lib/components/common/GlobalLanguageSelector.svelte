<script lang="ts">
	import { getI18n } from '$lib/utils/context';
	import { page } from '$app/stores';
	import { switchLanguage } from '$lib/navigation';

	import Tooltip from './Tooltip.svelte';

	const i18n = getI18n();

	let targetLocale: 'en-GB' | 'fr-CA';
	$: targetLocale = $i18n.language === 'en-GB' ? 'fr-CA' : 'en-GB';
	$: targetName = targetLocale === 'fr-CA' ? 'Français' : 'English';
</script>

<Tooltip content={targetName}>
	<button
		class="group flex cursor-pointer p-2 rounded-xl transition hover:bg-gray-50 dark:hover:bg-gray-850"
		aria-label={targetName}
		lang={targetLocale}
		on:click={() => switchLanguage($page.url, targetLocale)}
	>
		<div
			class="m-auto self-center text-sm font-medium text-gray-900 dark:text-white rounded transition"
		>
			{targetLocale === 'fr-CA' ? 'FR' : 'EN'}
		</div>
	</button>
</Tooltip>
