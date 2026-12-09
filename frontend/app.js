const tabButtons = [...document.querySelectorAll('.showcase-tab')];

function activateTab(button, moveFocus = false) {
  tabButtons.forEach((tab) => {
    const selected = tab === button;
    tab.classList.toggle('active', selected);
    tab.setAttribute('aria-selected', String(selected));
    tab.tabIndex = selected ? 0 : -1;
    const panel = document.getElementById(tab.getAttribute('aria-controls'));
    panel.hidden = !selected;
    panel.classList.toggle('active', selected);
  });
  if (moveFocus) button.focus();
}

tabButtons.forEach((button, index) => {
  button.addEventListener('click', () => activateTab(button));
  button.addEventListener('keydown', (event) => {
    let next = index;
    if (event.key === 'ArrowRight') next = (index + 1) % tabButtons.length;
    else if (event.key === 'ArrowLeft') next = (index - 1 + tabButtons.length) % tabButtons.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = tabButtons.length - 1;
    else return;
    event.preventDefault();
    activateTab(tabButtons[next], true);
  });
});

const menuToggle = document.querySelector('.menu-toggle');
const primaryNav = document.querySelector('.primary-nav');
menuToggle.addEventListener('click', () => {
  const open = menuToggle.getAttribute('aria-expanded') !== 'true';
  menuToggle.setAttribute('aria-expanded', String(open));
  menuToggle.setAttribute('aria-label', open ? 'Close navigation' : 'Open navigation');
  primaryNav.classList.toggle('open', open);
});
primaryNav.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => {
  primaryNav.classList.remove('open');
  menuToggle.setAttribute('aria-expanded', 'false');
  menuToggle.setAttribute('aria-label', 'Open navigation');
}));

const chatBody = document.querySelector('.chat-body');
const chatOptions = document.querySelector('.chat-options');
// MOCK DATA: scripted landing-page chat responses. Replace this map and the
// click handler below with backend API calls when the conversation UI is wired up.
const chatReplies = {
  orders: { user: 'I need help tracking an order.', bot: 'Absolutely. I can look into that for you. In a live Qubix flow, I would securely check your order details and share an update here.' },
  support: { user: 'I would like to talk to support.', bot: 'Of course. I would hand this conversation to the right teammate with the context they need to help you.' },
  solutions: { user: 'What can Qubix automate?', bot: 'Qubix can help with customer conversations, connected workflows, and useful insights. Explore the sections below to see how it all fits together.' }
};

chatOptions.querySelectorAll('button').forEach((button) => {
  button.addEventListener('click', () => {
    const reply = chatReplies[button.dataset.chat];
    if (!reply) return;
    const userBubble = document.createElement('div');
    userBubble.className = 'bubble user';
    userBubble.textContent = reply.user;
    const botBubble = document.createElement('div');
    botBubble.className = 'bubble bot';
    botBubble.textContent = reply.bot;
    chatOptions.replaceWith(userBubble, botBubble);
    chatBody.scrollTop = chatBody.scrollHeight;
  });
});

document.getElementById('year').textContent = new Date().getFullYear();
