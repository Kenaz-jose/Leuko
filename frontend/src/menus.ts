import './mono.css'
// close an open ⋯ or Add menu when the click lands anywhere else
document.addEventListener('click', (e) => {
  document.querySelectorAll('details.menu[open]').forEach((d) => { if (!d.contains(e.target as Node)) d.removeAttribute('open') })
})
