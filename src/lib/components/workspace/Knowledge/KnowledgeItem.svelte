<script lang="ts">
	import { createEventDispatcher } from 'svelte';
	import dayjs from 'dayjs';
	import relativeTime from 'dayjs/plugin/relativeTime';
	import { getI18n } from '$lib/utils/context';
	import { capitalizeFirstLetter } from '$lib/utils';

	import ItemMenu from './ItemMenu.svelte';
	import Badge from '$lib/components/common/Badge.svelte';
	import Tooltip from '$lib/components/common/Tooltip.svelte';

	const i18n = getI18n();
	const dispatch = createEventDispatcher();
	dayjs.extend(relativeTime);

	export let item: any;
</script>

<div class="relative rounded-xl">
	<button
		class="flex space-x-4 cursor-pointer text-left w-full px-3 py-2 pr-12 hover:bg-gray-50 dark:hover:bg-gray-850 transition rounded-xl"
		on:click={() => {
			dispatch('open');
		}}
		type="button"
	>
		<div class="w-full">
			<div class="flex items-center -mt-1">
				{#if item?.meta?.document}
					<Badge type="muted" content={$i18n.t('Document')} />
				{:else}
					<Badge type="success" content={$i18n.t('Collection')} />
				{/if}
			</div>

			<div class="self-center flex-1 px-1 mb-1">
				<div class="font-semibold line-clamp-1 h-fit">{item.name}</div>

				<div class="text-xs overflow-hidden text-ellipsis line-clamp-1">
					{item.description}
				</div>

				<div class="mt-3 flex justify-between">
					<div class="text-xs text-gray-500">
						<Tooltip
							content={item?.user?.email ?? $i18n.t('Deleted User')}
							className="flex shrink-0"
							placement="top-start"
						>
							{$i18n.t('By {{name}}', {
								name: capitalizeFirstLetter(
									item?.user?.name ?? item?.user?.email ?? $i18n.t('Deleted User')
								)
							})}
						</Tooltip>
					</div>
					<div class="text-xs text-gray-500 line-clamp-1">
						{$i18n.t('Updated')}
						{dayjs(item.updated_at * 1000).fromNow()}
					</div>
				</div>
			</div>
		</div>
	</button>
	<div class="absolute top-2 right-2 z-10 flex self-center -mr-1 translate-y-1">
		<ItemMenu on:delete={() => dispatch('delete')} />
	</div>
</div>
