const hamburgerBtn = document.getElementById('hamburger-btn');
const mobileMenu = document.getElementById('mobile-menu');


// ===============================
// MENÚ MOBILE
// ===============================

if (hamburgerBtn && mobileMenu) {

    hamburgerBtn.addEventListener('click', () => {

        mobileMenu.classList.toggle('hidden');

    });

}


// ===============================
// MENÚ USUARIO
// ===============================

const userMenuButton = document.getElementById('user-menu-button');
const userMenuDropdown = document.getElementById('user-menu-dropdown');

if (userMenuButton && userMenuDropdown) {

    userMenuButton.addEventListener('click', (event) => {

        event.stopPropagation();

        userMenuDropdown.classList.toggle('hidden');

    });


    document.addEventListener('click', (event) => {

        if (
            !userMenuButton.contains(event.target) &&
            !userMenuDropdown.contains(event.target)
        ) {

            userMenuDropdown.classList.add('hidden');

        }

    });

}


// ===============================
// INICIALIZACIÓN
// ===============================

document.addEventListener('DOMContentLoaded', () => {

    if (userMenuDropdown) {

        userMenuDropdown.classList.add('hidden');

    }

});