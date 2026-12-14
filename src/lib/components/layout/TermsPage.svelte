<script lang="ts">
	import { goto } from '$app/navigation';
	import { acceptTerms, getTermsStatus } from '$lib/apis/terms';
	import {
		TERMS_SUPPORT_EMAIL,
		TERMS_MAX_RETRY_ATTEMPTS,
		TERMS_RETRY_DELAY_MS
	} from '$lib/constants';
	import { toast } from 'svelte-sonner';
	import { onMount } from 'svelte';
	import { getRequestToken } from '$lib/services/auth';
	import { WEBUI_NAME } from '$lib/stores';

	import Terms from '$lib/components/layout/Terms.svelte';
	export let markdown: string;
	export let alternate: { href: string; lang: 'en-GB' | 'fr-CA'; name: string };
	export let copy: {
		documentTitle: string;
		title: string;
		returnToChat: string;
		checking: string;
		updating: string;
		accept: string;
		success: string;
		failure: string;
		repeatedFailure: string;
		supportLead: string;
		supportName: string;
	};

	let accepting = false;
	let accepted = false;
	let checkingTermsStatus = true;
	let termsStatusUnavailable = false;
	let acceptTermsFailureCount = 0;

	const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

	const runWithRetry = async <T,>(
		operation: (attempt: number) => Promise<T>,
		maxAttempts = TERMS_MAX_RETRY_ATTEMPTS
	): Promise<T> => {
		let lastError: unknown;

		for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
			try {
				return await operation(attempt);
			} catch (error) {
				lastError = error;
				if (attempt < maxAttempts) {
					await sleep(TERMS_RETRY_DELAY_MS * attempt);
				}
			}
		}

		if (lastError instanceof Error) {
			throw lastError;
		}

		throw new Error(`Operation failed after ${maxAttempts} retries`);
	};

	const loadTermsStatus = async () => {
		checkingTermsStatus = true;
		termsStatusUnavailable = false;

		try {
			const status = await runWithRetry(
				() => getTermsStatus(getRequestToken()),
				TERMS_MAX_RETRY_ATTEMPTS
			);
			accepted = !!status?.accepted_at;
		} catch (e) {
			termsStatusUnavailable = true;
		} finally {
			checkingTermsStatus = false;
		}
	};

	const handleAccept = async () => {
		accepting = true;

		try {
			await runWithRetry(() => acceptTerms(getRequestToken()), TERMS_MAX_RETRY_ATTEMPTS);

			acceptTermsFailureCount = 0;
			toast.success(copy.success);
			await goto('/');
		} catch (e) {
			acceptTermsFailureCount += 1;

			toast.error(
				acceptTermsFailureCount >= TERMS_MAX_RETRY_ATTEMPTS ? copy.repeatedFailure : copy.failure
			);
		} finally {
			accepting = false;
		}
	};

	onMount(loadTermsStatus);
</script>

<svelte:head>
	<title>{copy.documentTitle} | {$WEBUI_NAME}</title>
</svelte:head>

<main class="w-full h-screen max-h-[100dvh] overflow-y-auto bg-white dark:bg-gray-950">
	<div class="max-w-5xl mx-auto px-4 py-6 text-black dark:text-white">
		<div class="flex flex-col md:flex-row items-start md:items-center justify-between">
			<h1 class="text-3xl font-bold mb-2 md:mb-0 md:mr-4 dark:text-white">
				{copy.title}
			</h1>

			<div>
				{#if accepted}
					<a
						href="/"
						class="px-4 py-2 mr-2 bg-purple-800 text-white rounded-md hover:bg-purple-800/80 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-purple-600 focus-visible:ring-offset-2 dark:focus-visible:ring-purple-300"
					>
						{copy.returnToChat}
					</a>
				{/if}

				<a
					href={alternate.href}
					lang={alternate.lang}
					hreflang={alternate.lang}
					class="px-4 py-2 bg-purple-800 text-white rounded-md hover:bg-purple-800/80 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-purple-600 focus-visible:ring-offset-2 dark:focus-visible:ring-purple-300"
				>
					{alternate.name}
				</a>
			</div>
		</div>

		<div
			class="mt-2 p-3 w-full rounded-lg border border-neutral-500 text-neutral-900 dark:text-neutral-100 dark:bg-gray-900 shadow"
		>
			<Terms {markdown} />
		</div>

		<div class="mt-3 flex justify-center">
			{#if accepted}
				<button
					type="button"
					on:click={() => goto('/')}
					disabled={accepting || checkingTermsStatus}
					aria-busy={accepting || checkingTermsStatus}
					class="px-4 py-2 bg-purple-800 text-white rounded-md hover:bg-purple-800/80 disabled:opacity-50 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-purple-600 focus-visible:ring-offset-2 dark:focus-visible:ring-purple-300"
				>
					{#if checkingTermsStatus}
						{copy.checking}
					{:else}
						{copy.returnToChat}
					{/if}
				</button>
			{:else}
				<div
					class="flex w-full max-w-4xl flex-col items-center justify-center gap-2 sm:flex-row sm:flex-wrap sm:gap-3"
				>
					{#if !termsStatusUnavailable}
						<button
							type="button"
							on:click={handleAccept}
							disabled={accepting || checkingTermsStatus}
							aria-busy={accepting || checkingTermsStatus}
							class="px-4 py-2 bg-purple-800 text-white rounded-md hover:bg-purple-800/80 disabled:opacity-50 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-purple-600 focus-visible:ring-offset-2 dark:focus-visible:ring-purple-300"
						>
							{#if checkingTermsStatus}
								{copy.checking}
							{:else if accepting}
								{copy.updating}
							{:else}
								{copy.accept}
							{/if}
						</button>
					{/if}

					{#if termsStatusUnavailable}
						<div
							role="alert"
							class="inline-flex max-w-xl items-start gap-2 rounded-md border border-red-700/90 bg-white px-3 py-2 text-sm text-red-900 shadow-sm dark:border-red-400 dark:bg-gray-950 dark:text-red-200"
						>
							<span
								class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-current text-xs font-bold"
								>!</span
							>
							<p>
								{copy.supportLead}
								<a
									class="font-semibold underline underline-offset-2"
									href={`mailto:${TERMS_SUPPORT_EMAIL}`}>{copy.supportName}</a
								>.
							</p>
						</div>
					{/if}

					{#if acceptTermsFailureCount >= TERMS_MAX_RETRY_ATTEMPTS}
						<div
							role="alert"
							class="inline-flex max-w-xl items-start gap-2 rounded-md border border-red-700/90 bg-white px-3 py-2 text-sm text-red-900 shadow-sm dark:border-red-400 dark:bg-gray-950 dark:text-red-200"
						>
							<span
								class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-current text-xs font-bold"
								>!</span
							>
							<p>
								{copy.repeatedFailure}
							</p>
						</div>
					{/if}
				</div>
			{/if}
		</div>
	</div>
</main>
