// Help article: placeholder from Step 0. CA4 replaces this file with the real screen.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	frappe.pages["help-article"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Help article"), single_column: true });
		$("<p></p>").text(__("This screen is being built. Please check back soon.")).appendTo(page.main);
	};
})();
