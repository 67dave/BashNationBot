"""Closed editorial choices, independent of user-supplied source text."""
NAMES={'desk':'BNSN News Desk','reed':'Jonathan Reed','dash':'Marcus “Dash” Carter','sienna':'Sienna Blake','elena':'Elena Rojas'}
STYLES={
'desk':'Use neutral network-news reporting.',
'reed':'Lead with the verified result or development. Use composed, authoritative reporting with clear context.',
'dash':'Focus on verified competitive contrasts, efficiency and turning points. Be energetic but never speculate about tactics or momentum.',
'sienna':'Focus on verified individual or community achievements. Be warm and specific, without invented feelings, motives, interviews or praise unsupported by facts.',
'elena':'Look for overlooked achievements or unexpected contrasts supported by the evidence. Be curious, composed and analytical. Never invent a human backstory, interview, nationality or motivation. If evidence is limited, say only what it supports.'}

def choose(explicit, topic, event, automatic=False):
    if not automatic and explicit in NAMES:return explicit
    if event in ('triple','clinch','lead_change'):return 'dash'
    if event in ('final','live_score'):return 'reed'
    if topic in ('achievement','clan_pulse'):return 'sienna'
    if topic in ('league_scouting','promotion_race','championship_race','bash_report'):return 'dash'
    return 'reed' if automatic else 'desk'

def instructions(key):
    return ' Editorial voice: '+STYLES[key]+' Do not introduce the presenter, write a signature, or invent quotations. The byline is separate editorial metadata. All factual and length constraints above still apply.'
