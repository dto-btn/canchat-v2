<script lang="ts">
	import TermsPage from '$lib/components/layout/TermsPage.svelte';
	import { OLA_FRENCH_TERMS_PATH } from '$lib/constants';
	import markdown from '$lib/i18n/locales/en-GB/terms.md?raw';
</script>

<TermsPage
	{markdown}
	alternate={{ href: OLA_FRENCH_TERMS_PATH, lang: 'fr-CA', name: 'Français' }}
	copy={{
		documentTitle: 'Terms of Use',
		title: 'CANChat – Terms of Use',
		returnToChat: 'Return to CANChat',
		checking: 'Checking terms...',
		updating: 'Updating...',
		accept: 'I Accept Terms',
		success: 'Terms accepted. Redirecting to CANChat.',
		failure: 'Failed to record acceptance. Please try again.',
		repeatedFailure:
			'Repeated attempts to record acceptance have failed. Please wait a few minutes before retrying.',
		supportLead: 'Unable to verify terms status. Please contact',
		supportName: 'CANChat Support'
	}}
/>
