const $=id=>document.getElementById(id);
window.addEventListener('pywebviewready',async()=>{ $('version').textContent=await window.pywebview.api.version();$('count').textContent=await window.pywebview.api.persisted(); });
$('increment').onclick=async()=>{$('count').textContent=await window.pywebview.api.increment()};
$('open').onclick=()=>$('modal').showModal();$('close').onclick=()=>$('modal').close();$('slow').onclick=()=>setTimeout(()=>$('slow-result').textContent='Done',500);
$('error').onclick=()=>{console.error('fixture console error');throw Error('fixture exception')};$('network').onclick=()=>fetch('/not-found-fixture').catch(()=>{});
