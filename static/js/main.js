
document.addEventListener("DOMContentLoaded", function () {

    // Automatically hide flash messages after 4 seconds
    const alerts = document.querySelectorAll(".alert");

    alerts.forEach(function (alert) {
        setTimeout(function () {
            alert.style.opacity = "0";

            setTimeout(function () {
                alert.remove();
            }, 500);

        }, 4000);
    });

});
