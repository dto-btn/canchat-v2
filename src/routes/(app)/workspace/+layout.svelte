<script lang="ts">
	import { getI18n } from '$lib/utils/context';
	import { getSectionHeading } from '$lib/utils/routeHeading';

	import { onMount } from 'svelte';
	import { WEBUI_NAME, showSidebar, user } from '$lib/stores';
	import { authBootstrapReady } from '$lib/stores/auth';
	import { page } from '$app/stores';
	import { goto } from '$app/navigation';
	import { internalRoute, localizedRoute, sectionCurrent } from '$lib/utils/localizedRoutes';

	import NavbarExtras from '$lib/components/common/NavbarExtras.svelte';
	import MenuLines from '$lib/components/icons/MenuLines.svelte';

	const i18n = getI18n();
	let loaded = false;
	$: currentPath = internalRoute($page.url.pathname) ?? $page.url.pathname;
	$: layoutTitle = $i18n.t('Workspace');
	$: heading = getSectionHeading(
		currentPath,
		$i18n.t.bind($i18n),
		{
			models: () => $i18n.t('Models'),
			knowledge: () => $i18n.t('Knowledge'),
			prompts: () => $i18n.t('Prompts'),
			tools: () => $i18n.t('Tools'),
			metrics: () => $i18n.t('Metrics'),
			functions: () => $i18n.t('Functions')
		},
		layoutTitle
	);

	const waitForAuthBootstrap = async () => {
		if ($authBootstrapReady) {
			return;
		}

		await new Promise<void>((resolve) => {
			const unsubscribe = authBootstrapReady.subscribe((ready) => {
				if (!ready) {
					return;
				}

				unsubscribe();
				resolve();
			});
		});
	};

	$: isAdmin = $user?.role === 'admin';
	$: workspace = $user?.permissions?.workspace;
	$: sections = [
		{ path: '/workspace/models', label: $i18n.t('Models'), allowed: isAdmin || workspace?.models },
		{
			path: '/workspace/knowledge',
			label: $i18n.t('Knowledge'),
			allowed: isAdmin || workspace?.knowledge
		},
		{
			path: '/workspace/prompts',
			label: $i18n.t('Prompts'),
			allowed: isAdmin || workspace?.prompts
		},
		{ path: '/workspace/tools', label: $i18n.t('Tools'), allowed: isAdmin || workspace?.tools },
		{
			path: '/workspace/metrics',
			label: $i18n.t('Metrics'),
			allowed: isAdmin || $user?.role === 'analyst' || $user?.role === 'global_analyst'
		}
	];

	onMount(async () => {
		await waitForAuthBootstrap();

		if (!$user) {
			loaded = true;
			return;
		}

		const section = sections.find(({ path }) => sectionCurrent(currentPath, path));
		if (section && !section.allowed) await goto('/');

		loaded = true;
	});
</script>

<svelte:head>
	<title>
		{heading === layoutTitle ? heading : `${heading} - ${layoutTitle}`} | {$WEBUI_NAME}
	</title>
</svelte:head>

{#if loaded}
	<div
		class=" relative flex flex-col w-full h-screen max-h-[100dvh] transition-width duration-200 ease-in-out {$showSidebar
			? 'md:max-w-[calc(100%-260px)]'
			: ''} max-w-full"
	>
		<nav aria-label={$i18n.t('Workspace')} class="px-2.5 pt-1 backdrop-blur-xl drag-region">
			<div class="flex items-center gap-1 justify-between">
				<!-- Left Section: Sidebar Toggle and Links -->
				<div class="flex items-center gap-1">
					<!-- Sidebar Toggle -->
					<div class="{$showSidebar ? 'md:hidden' : ''} self-center flex flex-none items-center">
						<button
							id="sidebar-toggle-button"
							class="cursor-pointer p-1.5 flex rounded-xl hover:bg-gray-100 dark:hover:bg-gray-850 transition"
							on:click={() => {
								showSidebar.set(!$showSidebar);
							}}
							aria-label="Toggle Sidebar"
						>
							<div class="m-auto self-center">
								<MenuLines />
							</div>
						</button>
					</div>

					<!-- Links -->
					<div
						class="flex gap-1 scrollbar-none overflow-x-auto w-fit text-center text-sm font-medium rounded-full bg-transparent py-1 touch-auto pointer-events-auto"
					>
						{#each sections.filter((section) => section.allowed) as section (section.path)}
							{@const current = sectionCurrent(currentPath, section.path)}
							<a
								aria-current={current}
								class="min-w-fit rounded-full p-1.5 {current
									? 'underline underline-offset-4'
									: 'text-gray-300 dark:text-gray-600 hover:text-gray-700 dark:hover:text-white'} transition"
								href={localizedRoute(section.path, $i18n.language)}>{section.label}</a
							>
						{/each}
					</div>
				</div>

				<NavbarExtras />
			</div>
		</nav>

		<main class="pb-1 px-[18px] flex-1 max-h-full overflow-y-auto" id="workspace-container">
			<h1 class="sr-only">{heading}</h1>
			<slot />
		</main>
	</div>
{/if}
