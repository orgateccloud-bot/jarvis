// Marca padrão do HUD. Motor único (10/12/2026): um build serve os quatro JARVIS, e o perfil de cada processo
// (config/perfis/*.json) manda pelo /health o nome (JARVIS_ASSISTENTE), o astro (JARVIS_ASTRO) e as sugestões
// (JARVIS_SUGESTOES). Estes valores valem até o /health responder, ou numa API sem os campos.
export const NOME = 'JARVIS-IurisNotitia'   // padrão deste branch (jarvis-iurisnotitia)

/** Sugestões da tela vazia. */
export const SUGESTOES = ['Briefing do dia', 'O que está ocupando espaço no C:?', 'Quais processos estão pesando?',
  'Me lembra de beber água em 30 minutos']
