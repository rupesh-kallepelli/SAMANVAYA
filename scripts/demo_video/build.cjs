/* SAMANVAYA submission deck: structured pptxgenjs build (theme, layouts, placeholders, sections, notes). */
const pptxgen = require('pptxgenjs')
const fs = require('fs')
const path = require('path')
const React = require('react')
const ReactDOMServer = require('react-dom/server')
const sharp = require('sharp')
const Lu = require('react-icons/lu')
const { applyTheme } = require('C:/Users/kalle/AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/local-agent-mode-sessions/skills-plugin/041d6c18-31c1-4020-8d48-5364dc51a659/5e95d763-5944-4db2-b43f-cf17a4cc4d39/skills/pptx/scripts/apply_theme.js')

const D = __dirname
const OUT = path.join(D, 'SAMANVAYA-deck.pptx')
const HEX = { forest: '315C49', forestDark: '24453A', terra: 'C97858', sage: 'DCE8D9', charcoal: '303630', ivory: 'FAF8F2', sand: 'EEE8DC', muted: '6B716B', white: 'FFFFFF' }
const THEME = {
  name: 'SAMANVAYA', headFontFace: 'Cambria', bodyFontFace: 'Calibri',
  colors: { dk1: HEX.charcoal, lt1: HEX.white, dk2: HEX.forest, lt2: HEX.ivory, accent1: HEX.forest, accent2: HEX.terra,
    accent3: HEX.sage, accent4: HEX.sand, accent5: HEX.forestDark, accent6: HEX.muted, hlink: HEX.forest, folHlink: HEX.terra },
}
const URL = 'samanvaya-348635731675.asia-south1.run.app'
const GH = 'github.com/rupesh-kallepelli/SAMANVAYA'

async function icon(name, hex, px = 256) {
  const Cmp = Lu[name]
  if (!Cmp) throw new Error('missing icon ' + name)
  const svg = ReactDOMServer.renderToStaticMarkup(React.createElement(Cmp, { color: '#' + hex, size: px }))
  const buf = await sharp(Buffer.from(svg)).resize(px, px).png().toBuffer()
  return 'image/png;base64,' + buf.toString('base64')
}
const img = (f) => path.join(D, f)

async function main() {
  const pres = new pptxgen()
  pres.layout = 'LAYOUT_WIDE' // 13.33 x 7.5
  pres.title = 'SAMANVAYA: One City. One Connected Intelligence.'
  pres.author = 'SAMANVAYA team'
  pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace }
  const C = pres.SchemeColor
  const logo = 'image/png;base64,' + (await sharp(fs.readFileSync(img('logo.svg'))).resize(512, 512).png().toBuffer()).toString('base64')

  // ---------- layouts
  pres.defineSlideMaster({
    title: 'DARK', background: { color: HEX.forestDark },
    objects: [
      { placeholder: { options: { name: 'title', type: 'title', x: 0.8, y: 2.35, w: 11.7, h: 1.3, fontFace: 'Cambria', fontSize: 54, bold: true, color: C.background1, valign: 'bottom', align: 'left', margin: 0 }, text: 'Title' } },
      { placeholder: { options: { name: 'body', type: 'body', x: 0.8, y: 3.8, w: 11.7, h: 1.6, fontFace: 'Calibri', fontSize: 24, color: C.accent3, valign: 'top', align: 'left', margin: 0 }, text: 'Subtitle' } },
    ],
  })
  pres.defineSlideMaster({
    title: 'CONTENT', background: { color: HEX.white },
    margin: [0.5, 0.6, 0.6, 0.6],
    objects: [
      { placeholder: { options: { name: 'title', type: 'title', x: 0.6, y: 0.35, w: 12.1, h: 0.95, fontFace: 'Cambria', fontSize: 30, bold: true, color: C.text2, valign: 'middle', align: 'left', margin: 0 }, text: 'Title' } },
      { text: { text: 'SAMANVAYA  ·  working prototype  ·  fictional demo city "Navapur"', options: { x: 0.6, y: 7.0, w: 8, h: 0.3, fontFace: 'Calibri', fontSize: 10, color: HEX.muted, margin: 0 } } },
    ],
    slideNumber: { x: 12.2, y: 7.0, w: 0.5, h: 0.3, fontFace: 'Calibri', fontSize: 10, color: HEX.muted, align: 'right' },
  })

  // ---------- helpers
  const title = (s, t) => s.addText(t, { placeholder: 'title' })
  const card = (s, x, y, w, h, fill = HEX.ivory, name = 'card') => s.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x, y, w, h, rectRadius: 0.12, fill: { color: fill }, line: { color: HEX.sand, width: 0.75 }, objectName: name })
  const shot = (s, file, x, y, w, ratio, name) => {
    const h = w / ratio
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: x - 0.08, y: y - 0.08, w: w + 0.16, h: h + 0.16, rectRadius: 0.1, fill: { color: HEX.white },
      line: { color: HEX.sand, width: 1 }, shadow: { type: 'outer', color: '000000', opacity: 0.18, blur: 8, offset: 3, angle: 90 }, objectName: name + ' frame' })
    s.addImage({ path: img(file), x, y, w, h, objectName: name, altText: name })
    return h
  }
  const iconDot = async (s, name, x, y, d = 0.62, bg = HEX.sage, fg = HEX.forest) => {
    s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: bg }, line: { type: 'none' }, objectName: 'icon circle ' + name })
    s.addImage({ data: await icon(name, fg), x: x + d * 0.22, y: y + d * 0.22, w: d * 0.56, h: d * 0.56, objectName: 'icon ' + name, altText: '' })
  }
  const point = async (s, ic, head, body, x, y, w) => {
    await iconDot(s, ic, x, y)
    s.addText([{ text: head, options: { bold: true, fontSize: 17, color: C.text2, breakLine: true } },
      { text: body, options: { fontSize: 14, color: C.text1 } }], { x: x + 0.82, y: y - 0.05, w: w - 0.82, h: 0.95, valign: 'top', margin: 0, isTextBox: true, paraSpaceAfter: 2 })
  }
  const arrow = (s, x1, y1, x2, y2, name = 'arrow') => s.addShape(pres.shapes.LINE, {
    x: Math.min(x1, x2), y: Math.min(y1, y2), w: Math.abs(x2 - x1) || 0.001, h: Math.abs(y2 - y1) || 0.001,
    flipH: x2 < x1, flipV: y2 < y1, line: { color: HEX.muted, width: 1.5, endArrowType: 'triangle' }, objectName: name })

  // ===== 1. Title
  pres.addSection({ title: 'Opening' })
  let s = pres.addSlide({ masterName: 'DARK', sectionTitle: 'Opening' })
  s.addImage({ data: logo, x: 0.8, y: 0.9, w: 1.2, h: 1.2, objectName: 'logo', altText: 'SAMANVAYA logo' })
  s.addText('SAMANVAYA', { placeholder: 'title' })
  s.addText([{ text: 'One City. One Connected Intelligence.', options: { breakLine: true, color: HEX.white, fontFace: 'Cambria', fontSize: 30 } },
    { text: 'AI-powered municipal coordination, built with Google Gemini', options: { fontSize: 20 } }], { placeholder: 'body' })
  s.addText('Working prototype  ·  live on Google Cloud  ·  ' + URL, { x: 0.8, y: 6.55, w: 11.7, h: 0.4, fontSize: 14, color: HEX.sage, margin: 0, isTextBox: true })
  s.addNotes('SAMANVAYA means coordination in Sanskrit. It is a working prototype: a resident reports a civic problem once, in their own language, and Gemini turns it into coordinated work for every department and authority that must act. Everything shown runs live on Google Cloud; the city and its people are fictional.')

  // ===== 2. Problem
  pres.addSection({ title: 'Problem and idea' })
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Problem and idea' })
  title(s, 'One street problem, many departments, no coordination')
  const pains = [
    ['LuUsers', 'Residents repeat themselves', 'They don\'t know which office to call, often must use English or Hindi, and report the same thing to each team.'],
    ['LuBuilding2', 'Departments see only their queue', 'Dependent work is done in the wrong order, or twice.'],
    ['LuHardHat', 'Field teams get vague tickets', 'No photo, exact place or deadline, and jobs are closed without proof.'],
    ['LuEye', 'Officials can\'t see the whole city', 'Duplicates pile up, and nobody can check that "resolved" really means fixed.'],
  ]
  for (let i = 0; i < pains.length; i++) await point(s, pains[i][0], pains[i][1], pains[i][2], 0.6, 1.65 + i * 1.28, 6.6)
  card(s, 7.7, 1.65, 5.0, 4.95, HEX.sage, 'example card')
  s.addText('Example', { x: 8.05, y: 1.95, w: 4.3, h: 0.35, fontSize: 14, bold: true, color: HEX.terra, margin: 0, isTextBox: true })
  s.addText('A flooded road with a sparking pole needs three teams, in the right order', { x: 8.05, y: 2.35, w: 4.3, h: 1.3, fontFace: 'Cambria', fontSize: 22, bold: true, color: C.text2, margin: 0, valign: 'top', isTextBox: true })
  const order = [['1', 'Electrical', 'make the pole safe'], ['2', 'Drainage', 'clear the drain'], ['3', 'Roads', 'repair the surface after']]
  order.forEach(([n, team, what], i) => {
    const y = 3.95 + i * 0.82
    s.addShape(pres.shapes.OVAL, { x: 8.05, y, w: 0.5, h: 0.5, fill: { color: HEX.forest }, line: { type: 'none' }, objectName: 'step ' + n })
    s.addText(n, { x: 8.05, y, w: 0.5, h: 0.5, align: 'center', valign: 'middle', fontSize: 16, bold: true, color: HEX.white, margin: 0, isTextBox: true })
    s.addText([{ text: team + '  ', options: { bold: true, color: C.text2 } }, { text: what, options: { color: C.text1 } }], { x: 8.75, y, w: 3.7, h: 0.5, fontSize: 16, valign: 'middle', margin: 0, isTextBox: true })
  })
  s.addNotes('Today one street problem usually needs several departments, and each works alone. Take a flooded road with a sparking pole: electrical must make it safe before drainage can work, and roads repair the surface later. Residents repeat the complaint to each office, field teams get vague tickets, and officials cannot see the whole picture or check that a job was really done.')

  // ===== 3. Idea
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Problem and idea' })
  title(s, 'Report once: SAMANVAYA coordinates everyone who must act')
  // left: citizen
  card(s, 0.6, 2.0, 3.3, 3.6, HEX.ivory, 'citizen card')
  await iconDot(s, 'LuMessageCircle', 0.9, 2.3)
  s.addText([{ text: 'Resident reports once', options: { bold: true, fontSize: 18, color: C.text2, breakLine: true } },
    { text: 'Chat, photo or a live voice call', options: { breakLine: true } }, { text: 'Any of 23 Indian languages', options: { breakLine: true } }, { text: 'Location shared from the phone' }],
  { x: 0.9, y: 3.05, w: 2.8, h: 2.3, fontSize: 15, color: C.text1, valign: 'top', margin: 0, isTextBox: true, paraSpaceAfter: 6 })
  // middle: samanvaya
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 4.6, y: 1.65, w: 3.9, h: 4.3, rectRadius: 0.15, fill: { color: HEX.forest }, line: { type: 'none' }, objectName: 'samanvaya core' })
  s.addImage({ data: logo, x: 4.9, y: 1.95, w: 0.7, h: 0.7, objectName: 'logo small', altText: '' })
  s.addText('SAMANVAYA + Gemini', { x: 5.7, y: 1.95, w: 2.7, h: 0.7, fontFace: 'Cambria', fontSize: 19, bold: true, color: HEX.white, valign: 'middle', margin: 0, isTextBox: true })
  s.addText([
    { text: 'Understands issues, place, urgency', options: { bullet: true, breakLine: true } },
    { text: 'Finds duplicate reports nearby', options: { bullet: true, breakLine: true } },
    { text: 'Plans work in the right order', options: { bullet: true, breakLine: true } },
    { text: 'Routes to every team and authority', options: { bullet: true, breakLine: true } },
    { text: 'Tells the resident at each step', options: { bullet: true } }],
  { x: 4.95, y: 2.9, w: 3.35, h: 2.8, fontSize: 15, color: HEX.white, valign: 'top', margin: 0, isTextBox: true, paraSpaceAfter: 8 })
  // right: outputs
  const outs = [['LuBuilding2', 'Departments and field teams', 'work orders with place, photo, deadline'], ['LuBriefcase', 'Contractors', 'assigned jobs, proof, invoices'], ['LuSiren', 'Outside authorities', 'traffic police, power company, disaster response']]
  for (let i = 0; i < outs.length; i++) {
    const y = 1.75 + i * 1.42
    card(s, 9.2, y, 3.5, 1.2, HEX.ivory, 'output ' + outs[i][1])
    await iconDot(s, outs[i][0], 9.4, y + 0.29)
    s.addText([{ text: outs[i][1], options: { bold: true, fontSize: 15, color: C.text2, breakLine: true } }, { text: outs[i][2], options: { fontSize: 13, color: C.text1 } }],
      { x: 10.15, y: y + 0.12, w: 2.45, h: 0.96, valign: 'middle', margin: 0, isTextBox: true })
    arrow(s, 8.5, 3.8, 9.2, y + 0.6, 'arrow to ' + outs[i][1])
  }
  arrow(s, 3.9, 3.8, 4.6, 3.8, 'arrow citizen to core')
  s.addText('One shared record per problem, visible to every role that needs it', { x: 0.6, y: 6.25, w: 12.1, h: 0.45, fontSize: 16, italic: true, color: HEX.terra, align: 'center', margin: 0, isTextBox: true })
  s.addNotes('The idea is simple: report once. The resident uses chat, a photo or a live voice call in their own language. SAMANVAYA, with Gemini, understands the issues, the place and the urgency, checks for duplicates, plans the work in the right order, and routes it to every department, contractor and outside authority, then keeps the resident informed. Everyone works from one shared record.')

  // ===== 4. Roles
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Problem and idea' })
  title(s, 'Eight roles work from the same record, each with its own view')
  const roles = [
    ['LuUser', 'Citizen', 'Reports, tracks, hears updates, rates the fix'],
    ['LuHardHat', 'Field employee', 'Today\'s jobs by urgency, photo proof'],
    ['LuClipboardCheck', 'Supervisor', 'Assigns, approves, clears blockers'],
    ['LuSettings', 'Department admin', 'Staff, services, department rules'],
    ['LuBriefcase', 'Contractor', 'Assigned work orders, proof, invoices'],
    ['LuMonitor', 'Command centre', 'City map, duplicates, cross-team issues'],
    ['LuLandmark', 'Municipal admin', 'Service levels, escalations'],
    ['LuShieldCheck', 'System admin', 'Users, roles, audit and AI tool logs'],
  ]
  for (let i = 0; i < roles.length; i++) {
    const col = i % 4, row = Math.floor(i / 4)
    const x = 0.6 + col * 3.075, y = 1.7 + row * 2.55
    card(s, x, y, 2.85, 2.3, row === 0 && col === 0 ? HEX.sage : HEX.ivory, 'role ' + roles[i][1])
    await iconDot(s, roles[i][0], x + 0.25, y + 0.25)
    s.addText(roles[i][1], { x: x + 0.25, y: y + 1.0, w: 2.4, h: 0.4, fontSize: 17, bold: true, color: C.text2, margin: 0, isTextBox: true })
    s.addText(roles[i][2], { x: x + 0.25, y: y + 1.42, w: 2.4, h: 0.75, fontSize: 14, color: C.text1, valign: 'top', margin: 0, isTextBox: true })
  }
  s.addNotes('Eight roles share the platform. Each has its own dashboard and permissions: 28 permissions in all, enforced on the server, with record-level scoping so people only see what they should. Information flows in six directions: citizen to city and back, between departments, to and from the field, and out to authorities the city does not run.')

  // ===== 5. Voice
  pres.addSection({ title: 'Product' })
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Product' })
  title(s, 'A real two-way voice call, in the caller\'s own language')
  shot(s, 'img_call.png', 0.7, 1.75, 7.4, 960 / 360, 'Live voice call screenshot')
  s.addText('Live call on the deployed site: the caller spoke Hindi; Gemini Live placed the report "near Hanuman Temple" from the phone\'s GPS and found the matching open report.',
    { x: 0.7, y: 4.75, w: 7.4, h: 0.85, fontSize: 12, color: HEX.muted, margin: 0, valign: 'top', isTextBox: true })
  await point(s, 'LuMic', 'Interrupt any time', 'Gemini Live native audio stops speaking as soon as the caller talks, like a phone call.', 8.6, 1.8, 4.1)
  await point(s, 'LuMapPin', 'Location during the call', '"The drain right here" is placed on the map; a phone outside the city is told so honestly.', 8.6, 3.15, 4.1)
  await point(s, 'LuCheckCircle2', 'Reads back, then waits for yes', 'Nothing is filed until the caller agrees, and it never claims a filing the database did not record.', 8.6, 4.5, 4.1)
  s.addNotes('This is the centre of the demo video. It is not speech-to-text: it is a live, two-way call with Gemini Live. The caller can interrupt at any time. The phone shares its location, so "right here" lands on the map. Gemini reads the report back and files it only after a clear yes. In this call it also noticed a matching open report, so the caller was added to it instead of creating a duplicate.')

  // ===== 6. One message, many teams
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Product' })
  title(s, 'One message becomes coordinated work for several teams')
  card(s, 0.6, 1.75, 5.2, 2.2, HEX.forest, 'message bubble')
  s.addText([{ text: 'A resident types:', options: { fontSize: 14, color: HEX.sage, breakLine: true } },
    { text: '"Near Lakshmi Nagar main road the traffic signal is dead, a manhole is open and stray dogs are attacking people"', options: { fontFace: 'Cambria', fontSize: 18, color: HEX.white } }],
  { x: 0.9, y: 1.95, w: 4.6, h: 1.85, valign: 'top', margin: 0, isTextBox: true, paraSpaceAfter: 6 })
  const teams = [['LuDroplets', 'Water Supply & Sewerage', 'open manhole: work order'], ['LuHeartPulse', 'Public Health & Sanitation', 'stray animals: work order'], ['LuConstruction', 'Traffic Police (outside the city)', 'dead signal: forwarded, followed up']]
  for (let i = 0; i < teams.length; i++) await point(s, teams[i][0], teams[i][1], teams[i][2], 0.75, 4.3 + i * 0.85, 5.1)
  shot(s, 'img_multi.png', 6.55, 1.75, 6.05, 1420 / 900, 'Draft report with teams screenshot')
  s.addNotes('One message can need many teams. Here, a dead traffic signal, an open manhole and stray dogs in one sentence. Gemini splits it into three issues: a work order for Water and Sewerage, one for Public Health, and a request forwarded to the Traffic Police, which the city does not run, so the command centre is alerted to follow up. It also lists municipal assets nearby. The resident confirms before anything is sent.')

  // ===== 7. Coverage stats
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Product' })
  title(s, 'Built for every municipal problem, not just drains')
  const stats = [['23', 'Indian languages', 'all 22 scheduled languages plus English'], ['29', 'issue types', 'from potholes to illegal construction'], ['9', 'municipal departments', 'each with its own procedures'], ['3', 'outside authorities', 'traffic police, power, disaster response']]
  stats.forEach(([n, label, sub], i) => {
    const x = 0.6 + i * 3.075
    card(s, x, 1.7, 2.85, 2.3, i === 0 ? HEX.sage : HEX.ivory, 'stat ' + label)
    s.addText(n, { x: x + 0.25, y: 1.75, w: 2.4, h: 1.05, fontFace: 'Cambria', fontSize: 60, bold: true, color: i === 0 ? HEX.forest : HEX.terra, margin: 0, isTextBox: true })
    s.addText([{ text: label, options: { bold: true, fontSize: 17, color: C.text2, breakLine: true } }, { text: sub, options: { fontSize: 13, color: C.text1 } }],
      { x: x + 0.25, y: 2.8, w: 2.4, h: 1.1, valign: 'top', margin: 0, isTextBox: true })
  })
  shot(s, 'img_citizen.png', 0.7, 4.35, 6.2, 1940 / 720, 'What you can report screenshot')
  s.addText([
    { text: 'Drains and flooding · streetlights and fallen poles · roads, footpaths, trees', options: { bullet: true, breakLine: true } },
    { text: 'Water supply, dirty water, sewers, open manholes', options: { bullet: true, breakLine: true } },
    { text: 'Garbage, dumping, burning · mosquitoes, stray and dead animals, toilets, noise', options: { bullet: true, breakLine: true } },
    { text: 'Parks · encroachment, illegal construction, dangerous buildings', options: { bullet: true } }],
  { x: 7.4, y: 4.35, w: 5.3, h: 2.3, fontSize: 14, color: C.text1, valign: 'top', margin: 0, isTextBox: true, paraSpaceAfter: 6 })
  s.addNotes('Coverage matters: SAMANVAYA handles 29 municipal issue types across 9 departments, with official procedures for each and the Citizen Charter timelines. Traffic signals, power cuts and disasters are forwarded to the authority that owns them. Residents can use any of the 22 scheduled Indian languages or English, in text and voice.')

  // ===== 8. Field staff & proof
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Product' })
  title(s, 'Field staff hear their own work, and closure needs proof')
  shot(s, 'img_ravi.png', 0.7, 1.75, 7.2, 1900 / 880, 'Field employee assistant screenshot')
  s.addText('Ravi, a field employee, asks "What do I have to do today?" Gemini answers from his own work orders, most urgent first.',
    { x: 0.7, y: 5.25, w: 7.2, h: 0.6, fontSize: 12, color: HEX.muted, margin: 0, valign: 'top', isTextBox: true })
  await point(s, 'LuListChecks', 'Role-aware assistant', 'Supervisors get their queue, contractors their jobs, operators the whole city.', 8.45, 1.8, 4.25)
  await point(s, 'LuCamera', 'Photo evidence required', 'Before and after photos, checked and stored with the work order.', 8.45, 3.15, 4.25)
  await point(s, 'LuUserCheck', 'Someone else approves', 'Nobody can approve their own work; the resident can rate or reopen.', 8.45, 4.5, 4.25)
  s.addNotes('The same assistant knows who is asking. A field employee asks what to do today and hears their own jobs, most urgent first, by chat or by voice. Completing a job needs photo evidence, and a supervisor, never the same person, approves it. The resident is told when work starts and finishes.')

  // ===== 9. Command centre
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Product' })
  title(s, 'The command centre sees the whole city in one place')
  shot(s, 'img_command.png', 0.7, 1.7, 5.85, 2000 / 1500, 'Command centre screenshot')
  await point(s, 'LuMap', 'Live city map', 'Every open incident, work order and municipal asset on one map.', 7.2, 1.8, 5.5)
  await point(s, 'LuMerge', 'Duplicates merged', 'Many reports of one flooded junction become one record with many residents.', 7.2, 3.0, 5.5)
  await point(s, 'LuTimer', 'Deadlines and escalations', 'Service levels from the Citizen Charter; overdue and blocked work is flagged.', 7.2, 4.2, 5.5)
  await point(s, 'LuSparkles', 'AI situation summary', 'Gemini summarises what needs attention, citing the records it used.', 7.2, 5.4, 5.5)
  s.addNotes('Officials in the command centre see the whole city at once: incidents, work orders and assets on one map, duplicate reports merged, deadlines from the Citizen Charter tracked, and blocked or overdue work escalated.')

  // ===== 10. AI controls
  pres.addSection({ title: 'How it works' })
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'How it works' })
  title(s, 'Gemini acts only through 15 controlled tools')
  const gate = ['Gemini asks', 'Validate input', 'Role permission', 'Person says yes', 'Savepoint', 'Audit log']
  gate.forEach((g, i) => {
    const x = 0.6 + i * 1.98
    s.addShape(i === 0 ? pres.shapes.PENTAGON : pres.shapes.CHEVRON, { x, y: 1.75, w: 2.1, h: 0.95, fill: { color: i === 0 ? HEX.forest : i === 5 ? HEX.terra : HEX.sage }, line: { type: 'none' }, objectName: 'gate ' + g })
    s.addText(g, { x: x + (i === 0 ? 0.1 : 0.4), y: 1.75, w: 1.55, h: 0.95, fontSize: 15, bold: true, align: 'center', valign: 'middle', color: i === 0 || i === 5 ? HEX.white : HEX.forest, margin: 0, isTextBox: true })
  })
  s.addText('Every tool call passes the same gate before anything changes. Anything that changes records from chat waits for the person\'s yes.',
    { x: 0.6, y: 2.9, w: 12.1, h: 0.5, fontSize: 15, color: C.text1, margin: 0, isTextBox: true })
  const ai = [
    ['LuBrain', 'Understanding', 'Structured output: issue types, place, priority, safety hazards and language from one message.'],
    ['LuBookOpen', 'Grounded answers', 'Searches 13 official procedure documents and the Citizen Charter, with citations, filtered by role.'],
    ['LuShieldAlert', 'Safety in code', 'Open manholes, fallen poles and dirty water get a minimum priority, whatever the model says.'],
    ['LuHand', 'People decide', 'Approvals, payments and closures are human-only. No AI tool can approve.'],
  ]
  for (let i = 0; i < ai.length; i++) {
    const x = 0.6 + (i % 2) * 6.15, y = 3.65 + Math.floor(i / 2) * 1.6
    card(s, x, y, 5.95, 1.4, HEX.ivory, 'ai ' + ai[i][1])
    await point(s, ai[i][0], ai[i][1], ai[i][2], x + 0.25, y + 0.3, 5.55)
  }
  s.addNotes('Trust is designed in. Gemini can act only through 15 named tools. Every call is validated, checked against the person\'s role, confirmed by the person when it changes records, run inside a database savepoint, and written to the AI tool log. Answers about rules cite official documents. Safety rules sit in code, and decisions such as approvals and payments stay with people. If Gemini is unavailable, chat falls back to other Gemini models, then to a clearly labelled rule-based engine.')

  // ===== 11. Architecture
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'How it works' })
  title(s, 'Runs on Google Cloud in Mumbai, with Gemini on Vertex AI')
  const box = (x, y, w, h, head, sub, fill, name, headColor = C.text2) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.1, fill: { color: fill }, line: { color: HEX.forest, width: 1 }, objectName: name })
    s.addText([{ text: head, options: { bold: true, fontSize: 16, color: headColor, breakLine: true } }, { text: sub, options: { fontSize: 13, color: C.text1 } }],
      { x: x + 0.2, y: y + 0.1, w: w - 0.4, h: h - 0.2, valign: 'middle', margin: 0, isTextBox: true })
  }
  box(0.6, 2.75, 2.5, 1.5, 'Browser', 'Chrome or Edge, phone or laptop; microphone and GPS', HEX.ivory, 'browser')
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 3.7, y: 1.6, w: 5.0, h: 3.85, rectRadius: 0.12, fill: { color: HEX.sage }, line: { color: HEX.forest, width: 2 }, objectName: 'cloud run' })
  s.addText('Cloud Run · one service · asia-south1', { x: 3.95, y: 1.72, w: 4.5, h: 0.45, fontSize: 16, bold: true, color: C.text2, margin: 0, isTextBox: true })
  box(3.95, 2.25, 4.5, 0.95, 'React web app', 'served by the API from the same address', HEX.white, 'web app')
  box(3.95, 3.3, 4.5, 0.95, 'FastAPI + AI tool gate', '15 tools, 28 permissions, audit log', HEX.white, 'api')
  box(3.95, 4.35, 4.5, 0.95, 'Live voice relay', 'WebSocket: 16 kHz mic in, 24 kHz speech out', HEX.white, 'voice relay')
  box(9.3, 2.5, 3.4, 2.0, 'Gemini on Vertex AI', '3.8 Flash for chat, 3.8 Live for voice; signs in as the service account, no API key', HEX.ivory, 'gemini')
  box(3.7, 5.85, 2.9, 0.95, 'Cloud SQL', 'PostgreSQL 16, 31 tables', HEX.ivory, 'cloud sql')
  box(6.85, 5.85, 2.75, 0.95, 'Cloud Storage', 'photo evidence', HEX.ivory, 'storage')
  box(9.85, 5.85, 2.85, 0.95, 'Secret Manager', 'database address, login key', HEX.ivory, 'secrets')
  arrow(s, 3.1, 3.5, 3.7, 3.5, 'browser to run'); arrow(s, 8.7, 3.5, 9.3, 3.5, 'run to gemini')
  arrow(s, 5.15, 5.45, 5.15, 5.85, 'run to sql'); arrow(s, 8.2, 5.45, 8.2, 5.85, 'run to storage'); arrow(s, 8.7, 5.2, 10.6, 5.85, 'run to secrets')
  s.addText('About $12–20 a month on Google Cloud credits, mostly the database', { x: 0.6, y: 4.6, w: 2.8, h: 1.0, fontSize: 13, italic: true, color: HEX.terra, margin: 0, valign: 'top', isTextBox: true })
  s.addNotes('The whole prototype is one Cloud Run service in Mumbai: the React app, the FastAPI API with the tool gate, and the live voice relay share one secure address. Gemini runs on Vertex AI, signing in as the service account, so there is no key to leak. Data is in Cloud SQL PostgreSQL, photos in a private Cloud Storage bucket, and secrets in Secret Manager. It costs roughly 12 to 20 dollars a month, mostly the database.')

  // ===== 12. Real vs simulated
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'How it works' })
  title(s, 'The software is real; the city and its people are not')
  const col = async (x, head, ic, items, fill) => {
    card(s, x, 1.7, 5.95, 3.15, fill, head)
    await iconDot(s, ic, x + 0.3, 1.95)
    s.addText(head, { x: x + 1.1, y: 1.95, w: 4.6, h: 0.62, fontSize: 19, bold: true, color: C.text2, valign: 'middle', margin: 0, isTextBox: true })
    s.addText(items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1 } })),
      { x: x + 0.35, y: 2.8, w: 5.3, h: 1.95, fontSize: 15, color: C.text1, valign: 'top', margin: 0, isTextBox: true, paraSpaceAfter: 6 })
  }
  await col(0.6, 'Real', 'LuCheckCircle2', ['Gemini text and live voice, tool calls, document search', 'Database, roles, permissions, audit log', 'Photo upload and storage', 'Browser microphone and GPS'], HEX.sage)
  await col(6.75, 'Simulated or fictional', 'LuFlaskConical', ['The city of Navapur, its wards and landmarks', 'All 29 demo people and 30 past incidents', 'Forwarding to traffic police and power company', 'SMS and WhatsApp notifications'], HEX.ivory)
  s.addText('Known limits', { x: 0.6, y: 5.1, w: 12.1, h: 0.4, fontSize: 17, bold: true, color: HEX.terra, margin: 0, isTextBox: true })
  s.addText([
    { text: 'Interface text in 20 languages is machine-translated, not yet reviewed by native speakers; voice is unverified for 9 smaller languages', options: { bullet: true, breakLine: true } },
    { text: 'Calls end after about 15 minutes with no automatic reconnection; one server instance suits a demo, not a whole city', options: { bullet: true } }],
  { x: 0.6, y: 5.5, w: 12.1, h: 1.3, fontSize: 14, color: C.text1, valign: 'top', margin: 0, isTextBox: true, paraSpaceAfter: 6 })
  s.addNotes('We are explicit about what is real. Gemini, the database, permissions, photo storage, the microphone and GPS are real. The city, its people and records are fictional and labelled as such, and forwarding to outside authorities and SMS are simulated. Known limits: machine-translated interface text, unverified voice quality in nine smaller languages, no call reconnection yet, and a single server instance.')

  // ===== 13. Roadmap
  pres.addSection({ title: 'Next steps' })
  s = pres.addSlide({ masterName: 'CONTENT', sectionTitle: 'Next steps' })
  title(s, 'Next: a three-month pilot in one city zone')
  const steps = [['Pilot readiness', 'Native-speaker review of languages, call reconnection, multi-instance messaging'], ['Real channels', 'WhatsApp and SMS updates, a toll-free number on the same voice assistant'],
    ['Real city data', 'Ward boundaries, asset registers and staff lists from a partner city, PostGIS'], ['Integrations', 'Existing grievance portal, power outage system, traffic control room'],
    ['Pilot', 'One zone for three months: time to resolve, repeat complaints, citizen ratings']]
  s.addShape(pres.shapes.LINE, { x: 1.3, y: 2.35, w: 9.9, h: 0, line: { color: HEX.sage, width: 3 }, objectName: 'timeline' })
  steps.forEach(([h, b], i) => {
    const x = 0.6 + i * 2.48
    s.addShape(pres.shapes.OVAL, { x: x + 0.3, y: 1.95, w: 0.8, h: 0.8, fill: { color: i === 4 ? HEX.terra : HEX.forest }, line: { color: HEX.white, width: 3 }, objectName: 'milestone ' + (i + 1) })
    s.addText(String(i + 1), { x: x + 0.3, y: 1.95, w: 0.8, h: 0.8, fontSize: 20, bold: true, color: HEX.white, align: 'center', valign: 'middle', margin: 0, isTextBox: true })
    card(s, x, 3.05, 2.28, 2.3, i === 4 ? HEX.sage : HEX.ivory, 'step ' + h)
    s.addText([{ text: h, options: { bold: true, fontSize: 17, color: C.text2, breakLine: true } }, { text: b, options: { fontSize: 14, color: C.text1 } }],
      { x: x + 0.2, y: 3.25, w: 1.9, h: 2.0, valign: 'top', margin: 0, isTextBox: true, paraSpaceAfter: 6 })
  })
  s.addText('Measured on: time to resolve, repeat complaints for the same place, and citizen ratings of the fix', { x: 0.6, y: 5.75, w: 12.1, h: 0.45, fontSize: 15, italic: true, color: HEX.terra, align: 'center', margin: 0, isTextBox: true })
  s.addNotes('Next we would prepare for a pilot: native-speaker review, call reconnection and multi-instance messaging; real channels such as WhatsApp, SMS and a toll-free number; real ward and asset data from a partner city; integrations with existing systems; and then a three-month pilot in one zone, measured on time to resolve, repeat complaints and citizen ratings.')

  // ===== 14. Closing
  s = pres.addSlide({ masterName: 'DARK', sectionTitle: 'Next steps' })
  s.addImage({ data: logo, x: 0.8, y: 0.9, w: 1.2, h: 1.2, objectName: 'logo', altText: 'SAMANVAYA logo' })
  s.addText('Try SAMANVAYA', { placeholder: 'title' })
  s.addText([{ text: URL, options: { breakLine: true, color: HEX.white, bold: true } },
    { text: GH, options: { breakLine: true } },
    { text: 'One-click demo accounts · password demo1234 · demo video in the repository', options: { fontSize: 18 } }], { placeholder: 'body' })
  s.addText('One City. One Connected Intelligence.', { x: 0.8, y: 6.45, w: 11.7, h: 0.5, fontFace: 'Cambria', fontSize: 20, italic: true, color: HEX.sage, margin: 0, isTextBox: true })
  s.addNotes('Thank you. The prototype is live at the address on screen, with one-click demo accounts for every role; the password is demo1234. The code and the demo video are on GitHub.')

  await pres.writeFile({ fileName: OUT })
  await applyTheme(OUT, THEME)
  console.log('wrote', OUT)
}
main().catch((e) => { console.error(e); process.exit(1) })
