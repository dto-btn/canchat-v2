<script lang="ts">
	import { WEBUI_BASE_URL } from '$lib/constants';
	import { getI18n } from '$lib/utils/context';

	export let imageUrl: string | undefined;
	export let className: string;
	export let alt = '';

	const i18n = getI18n();
</script>

<img
	crossorigin="anonymous"
	src={imageUrl ??
		($i18n.language === 'dg-DG' ? '/doge.png' : `${WEBUI_BASE_URL}/static/favicon.png`)}
	class="{className} rounded-full border-[1px] border-gray-200 dark:border-none"
	{alt}
	draggable="false"
/>
