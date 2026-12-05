/* Apply saved theme before first paint (avoids a light flash in dark mode). */
(function () { try { var t = localStorage.getItem('covalent-theme'); if (t) document.documentElement.setAttribute('data-theme', t); } catch (e) {} })();
