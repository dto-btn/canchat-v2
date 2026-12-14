<script lang="ts">
	import TermsPage from '$lib/components/layout/TermsPage.svelte';
	import { OLA_ENGLISH_TERMS_PATH } from '$lib/constants';
	import markdown from '$lib/i18n/locales/fr-CA/terms.md?raw';
</script>

<TermsPage
	{markdown}
	alternate={{ href: OLA_ENGLISH_TERMS_PATH, lang: 'en-GB', name: 'English' }}
	copy={{
		documentTitle: "Conditions d'utilisation",
		title: "CANChat – Conditions d'utilisation",
		returnToChat: 'Retour à CANChat',
		checking: 'Vérification des conditions...',
		updating: 'Mise à jour...',
		accept: "J'accepte les conditions",
		success: 'Conditions acceptées. Redirection vers CANChat.',
		failure: "Échec de l'enregistrement de l'acceptation des conditions. Veuillez réessayer.",
		repeatedFailure:
			"Les tentatives répétées d'enregistrement de l'acceptation ont échoué. Veuillez patienter quelques minutes avant de réessayer.",
		supportLead: "Impossible de vérifier l'état des conditions. Veuillez contacter",
		supportName: "l'assistance CANChat"
	}}
/>
