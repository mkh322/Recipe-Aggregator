(function(){
 const names=['catalog','shopping','profile'];
 const main=document.querySelector('main');
 const original=[...main.children];
 const recipes=document.createElement('div'); recipes.id='page-recipes';
 const shopping=document.getElementById('shopping');
 const profile=document.getElementById('profile');
 original.forEach(el=>{if(el!==shopping&&el!==profile)recipes.append(el)});
 main.append(recipes,shopping,profile);
 recipes.classList.add('app-page');shopping.classList.add('app-page');profile.classList.add('app-page');
 const pages={catalog:recipes,shopping,profile};
 function render(){let key=location.hash.slice(1);if(!names.includes(key))key='catalog';for(const name of names){pages[name].hidden=name!==key;const link=document.querySelector('nav a[href="#'+name+'"]');link.classList.toggle('active',name===key);if(name===key)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');}window.scrollTo(0,0)}
 window.addEventListener('hashchange',render);render();
})();
