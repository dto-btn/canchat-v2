<script lang="ts">
	import DOMPurify from 'dompurify';

	import { onDestroy } from 'svelte';

	import tippy, { type Instance, type Placement } from 'tippy.js';

	export let placement: Placement = 'top';
	export let content = `I'm a tooltip!`;
	export let touch = true;
	export let className = 'flex';
	export let theme = '';
	export let offset: [number, number] = [0, 4];
	export let allowHTML = true;
	export let popperOptions: Record<string, any> = {};
	export let tippyOptions: Record<string, any> = {};
	export let tooltipID = '';
	export let describe = false;

	let tooltipElement: HTMLDivElement;
	let tooltipInstance: Instance | undefined;
	$: descriptionId =
		describe && content && tooltipInstance
			? `tooltip-description-${tooltipInstance.id}`
			: undefined;

	const hideOnEsc = {
		name: 'hideOnEsc',
		defaultValue: true,
		fn({ reference, popper, hide }: Instance) {
			function onKeyDown(event: KeyboardEvent) {
				if (event.key === 'Escape') {
					const ownsFocus =
						reference.contains(document.activeElement) || popper.contains(document.activeElement);
					hide();
					if (ownsFocus) {
						event.preventDefault();
						event.stopPropagation();
					}
				}
			}

			return {
				onShow() {
					window.addEventListener('keydown', onKeyDown, true);
				},
				onHide() {
					window.removeEventListener('keydown', onKeyDown, true);
				}
			};
		}
	};

	$: if (tooltipElement && content) {
		if (tooltipInstance) {
			tooltipInstance.setContent(DOMPurify.sanitize(content));
		} else {
			tooltipInstance = tippy(tooltipElement, {
				appendTo: () => document.body,
				content: DOMPurify.sanitize(content),
				trigger: 'mouseenter focus focusin',
				interactive: true,
				placement: placement,
				aria: {
					content: 'auto',
					expanded: false
				},
				allowHTML: allowHTML,
				touch: touch,
				...(theme !== '' ? { theme } : { theme: 'dark' }),
				arrow: false,
				offset: offset,
				...tippyOptions,
				plugins: [hideOnEsc],
				popperOptions: popperOptions
			});
		}
	} else if (tooltipInstance && content === '') {
		tooltipInstance.destroy();
		tooltipInstance = undefined;
	}

	onDestroy(() => {
		if (tooltipInstance) {
			tooltipInstance.destroy();
		}
	});
</script>

<div bind:this={tooltipElement} class={className}>
	<slot {descriptionId} />
	{#if descriptionId}
		<span id={descriptionId} hidden
			>{allowHTML
				? DOMPurify.sanitize(content, { RETURN_DOM_FRAGMENT: true }).textContent
				: content}</span
		>
	{/if}
</div>
