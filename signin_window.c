/*
 * signin_window - A store's own sign-in page in a WebKitGTK window. Epic's bot
 * check refuses the app's main browser engine (Qt), but not this one.
 *
 * Usage: signin-window <title> <data folder> <url> <user agent> [<url> <user agent>]
 * The second pair is tried if the store's check refuses the first. An empty
 * user agent means WebKit's own.
 *
 * Prints what the store handed back and exits with 0. Other exit codes:
 * 4 = the user closed the window, 5 = they'd rather use their web browser.
 */
#include <string.h>
#include <webkit2/webkit2.h>

enum { CLOSED = 4, USE_BROWSER = 5 };

static int result = CLOSED;
static char **attempts; /* url, user agent, url, user agent, NULL */
static gboolean refused_twice;
static GtkWidget *address, *notice, *notice_text, *progress;

static void finish(const char *value) {
    if (result == 0)
        return;
    result = 0;
    g_print("%s\n", value);
    gtk_main_quit();
}

static void use_browser(void) {
    result = USE_BROWSER;
    gtk_main_quit();
}

/* https://localhost/launcher/authorized?code=...: nothing listens there, so it's caught on the way. */
static gboolean is_answer(const char *uri) {
    return uri && g_regex_match_simple("^https?://localhost(:\\d+)?/[^#]*[?&]code=[0-9A-Za-z]", uri, 0, 0);
}

static void start(WebKitWebView *view) {
    WebKitSettings *settings = webkit_web_view_get_settings(view);
    webkit_settings_set_user_agent(settings, *attempts[1] ? attempts[1] : NULL);
    webkit_web_view_load_uri(view, attempts[0]);
}

static void on_refused(WebKitWebView *view) {
    if (attempts[2]) {
        attempts += 2;
        gtk_label_set_text(GTK_LABEL(notice_text), "Epic's security check didn't go through. Please try once more.");
        start(view);
    } else {
        refused_twice = TRUE;
        gtk_label_set_text(GTK_LABEL(notice_text), "Epic's security check still isn't letting this window through. You can sign in with your web browser instead.");
    }
    gtk_widget_show(notice);
}

/* The failed request's reply can't be read, and a wrong password fails the same way, so look at what the page
 * says. The script runs in its own world, where the page can't see it. In other languages than English this
 * finds nothing, and the button at the bottom is the way out. */
static void on_message(GObject *view, GAsyncResult *res, gpointer data) {
    JSCValue *value = webkit_web_view_evaluate_javascript_finish(WEBKIT_WEB_VIEW(view), res, NULL);
    if (value && jsc_value_to_boolean(value) && !refused_twice)
        on_refused(WEBKIT_WEB_VIEW(view));
    g_clear_object(&value);
}

static gboolean look_for_refusal(gpointer view) {
    webkit_web_view_evaluate_javascript(view, "/incorrect response|captcha_invalid/i.test(document.body ? document.body.innerText : '')",
                                        -1, "signin-window", NULL, NULL, on_message, NULL);
    return G_SOURCE_REMOVE;
}

static void on_resource_done(WebKitWebResource *resource, gpointer view) {
    static guint timer;
    WebKitURIResponse *response = webkit_web_resource_get_response(resource);
    if (response && webkit_uri_response_get_status_code(response) >= 400 && strstr(webkit_web_resource_get_uri(resource), "/id/api/")) {
        if (timer && g_main_context_find_source_by_id(NULL, timer))
            g_source_remove(timer);
        timer = g_timeout_add(1200, look_for_refusal, view); /* give the page time to show it */
    }
}

static void on_resource(WebKitWebView *view, WebKitWebResource *resource, WebKitURIRequest *request, gpointer data) {
    g_signal_connect_object(resource, "finished", G_CALLBACK(on_resource_done), view, 0);
}

static void on_text(GObject *view, GAsyncResult *res, gpointer data) {
    JSCValue *value = webkit_web_view_evaluate_javascript_finish(WEBKIT_WEB_VIEW(view), res, NULL);
    if (!value)
        return;
    char *text = jsc_value_to_string(value);
    if (strstr(text, "authorizationCode") || strstr(text, "corrective_action_required"))
        finish(g_strdelimit(text, "\r\n", ' '));
    g_free(text);
    g_object_unref(value);
}

static void on_load(WebKitWebView *view, WebKitLoadEvent event, gpointer data) {
    const char *uri = webkit_web_view_get_uri(view);
    if (event == WEBKIT_LOAD_FINISHED && uri && g_str_has_prefix(uri, "https://www.epicgames.com/id/api/redirect"))
        webkit_web_view_evaluate_javascript(view, "document.body ? document.body.innerText : ''", -1, "signin-window", NULL, NULL, on_text, NULL);
}

static gboolean on_policy(WebKitWebView *view, WebKitPolicyDecision *decision, WebKitPolicyDecisionType type, gpointer data) {
    if (type == WEBKIT_POLICY_DECISION_TYPE_RESPONSE)
        return FALSE;
    WebKitNavigationAction *action = webkit_navigation_policy_decision_get_navigation_action(WEBKIT_NAVIGATION_POLICY_DECISION(decision));
    const char *uri = webkit_uri_request_get_uri(webkit_navigation_action_get_request(action));
    if (is_answer(uri)) {
        webkit_policy_decision_ignore(decision);
        finish(uri);
        return TRUE;
    }
    if (g_str_has_prefix(uri, "https://") || g_str_has_prefix(uri, "about:") || g_str_has_prefix(uri, "blob:") || g_str_has_prefix(uri, "data:"))
        return FALSE;
    webkit_policy_decision_ignore(decision);
    return TRUE;
}

static gboolean on_failed(WebKitWebView *view, WebKitLoadEvent event, const char *uri, GError *error, gpointer data) {
    if (is_answer(uri)) {
        finish(uri);
        return TRUE;
    }
    if (g_error_matches(error, WEBKIT_NETWORK_ERROR, WEBKIT_NETWORK_ERROR_CANCELLED) || g_error_matches(error, WEBKIT_POLICY_ERROR, WEBKIT_POLICY_ERROR_FRAME_LOAD_INTERRUPTED_BY_POLICY_CHANGE))
        return TRUE;
    g_printerr("Couldn't open a page: %s\n", error->message);
    char *text = g_strdup_printf("The page couldn't be opened: %s. Check your internet connection, then close this window and try again.", error->message);
    gtk_label_set_text(GTK_LABEL(notice_text), text);
    g_free(text);
    gtk_widget_show(notice);
    return TRUE;
}

/* The real address is always shown, so people can see whose page they're typing into. */
static void on_uri(WebKitWebView *view, GParamSpec *spec, gpointer label) {
    const char *uri = webkit_web_view_get_uri(view);
    GUri *parsed = uri ? g_uri_parse(uri, G_URI_FLAGS_PARSE_RELAXED, NULL) : NULL;
    if (parsed && g_uri_get_host(parsed) && *g_uri_get_host(parsed)) {
        char *text = g_strdup_printf("%s://%s", g_uri_get_scheme(parsed), g_uri_get_host(parsed));
        gtk_label_set_text(GTK_LABEL(label), text);
        g_free(text);
    }
    if (parsed)
        g_uri_unref(parsed);
}

static void on_progress(WebKitWebView *view, GParamSpec *spec, gpointer data) {
    double done = webkit_web_view_get_estimated_load_progress(view);
    gtk_progress_bar_set_fraction(GTK_PROGRESS_BAR(progress), done < 1 ? done : 0);
}

static void on_crash(WebKitWebView *view, WebKitWebProcessTerminationReason reason, gpointer data) {
    g_printerr("The page's process ended (reason %d).\n", reason);
    result = 1;
    gtk_main_quit();
}

static GtkWidget *on_popup(WebKitWebView *view, WebKitNavigationAction *action, gpointer parent);

static void prepare(WebKitWebView *view, gpointer window) {
    GdkRGBA dark = { 0.07, 0.07, 0.08, 1 };
    webkit_web_view_set_background_color(view, &dark);
    g_signal_connect(view, "decide-policy", G_CALLBACK(on_policy), NULL);
    g_signal_connect(view, "load-failed", G_CALLBACK(on_failed), NULL);
    g_signal_connect(view, "create", G_CALLBACK(on_popup), window);
}

/* Such as "Sign in with Google". */
static GtkWidget *on_popup(WebKitWebView *view, WebKitNavigationAction *action, gpointer parent) {
    GtkWidget *window = gtk_window_new(GTK_WINDOW_TOPLEVEL), *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    GtkWidget *label = gtk_label_new(""), *popup = webkit_web_view_new_with_related_view(view);
    gtk_window_set_title(GTK_WINDOW(window), gtk_window_get_title(GTK_WINDOW(parent)));
    gtk_window_set_transient_for(GTK_WINDOW(window), GTK_WINDOW(parent));
    gtk_window_set_default_size(GTK_WINDOW(window), 540, 700);
    gtk_container_add(GTK_CONTAINER(window), box);
    gtk_box_pack_start(GTK_BOX(box), label, FALSE, FALSE, 8);
    gtk_box_pack_start(GTK_BOX(box), popup, TRUE, TRUE, 0);
    prepare(WEBKIT_WEB_VIEW(popup), window);
    g_signal_connect(popup, "notify::uri", G_CALLBACK(on_uri), label);
    g_signal_connect_swapped(popup, "ready-to-show", G_CALLBACK(gtk_widget_show_all), window);
    g_signal_connect_swapped(popup, "close", G_CALLBACK(gtk_widget_destroy), window);
    return popup;
}

int main(int argc, char **argv) {
    if (argc != 5 && argc != 7) {
        g_printerr("Usage: signin-window <title> <data folder> <url> <user agent> [<url> <user agent>]\n");
        return 2;
    }
    if (!gtk_init_check(&argc, &argv)) {
        g_printerr("No display.\n");
        return 1;
    }
    attempts = argv + 3;

    GtkCssProvider *css = gtk_css_provider_new();
    gtk_css_provider_load_from_data(css,
        "window, box { background: rgb(36,39,44); color: rgb(239,240,241); }"
        ".notice { background: rgb(61,52,30); }"
        "button { background: rgb(49,54,59); color: rgb(239,240,241); border: 1px solid rgb(80,86,92); padding: 6px 12px; text-shadow: none; box-shadow: none; }"
        "button.link { background: none; border: none; color: rgb(150,180,205); padding: 8px; }"
        "progressbar, progressbar trough, progressbar progress { min-height: 2px; border: none; border-radius: 0; background: none; }"
        "progressbar progress { background: rgb(85,161,205); }", -1, NULL);
    gtk_style_context_add_provider_for_screen(gdk_screen_get_default(), GTK_STYLE_PROVIDER(css), GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);

    char *cookies = g_build_filename(argv[2], "cookies", NULL), *cache = g_build_filename(argv[2], "cache", NULL);
    WebKitWebsiteDataManager *manager = webkit_website_data_manager_new("base-data-directory", argv[2], "base-cache-directory", cache, NULL);
    WebKitWebContext *context = webkit_web_context_new_with_website_data_manager(manager);
    if (g_str_equal(g_get_language_names()[0], "C") || g_str_has_prefix(g_get_language_names()[0], "C.")) {
        const char *english[] = { "en-US", "en", NULL }; /* no real browser asks for pages in "C" */
        webkit_web_context_set_preferred_languages(context, english);
    }
    webkit_cookie_manager_set_persistent_storage(webkit_web_context_get_cookie_manager(context), cookies, WEBKIT_COOKIE_PERSISTENT_STORAGE_SQLITE);
    WebKitWebView *view = WEBKIT_WEB_VIEW(webkit_web_view_new_with_context(context));
    WebKitSettings *settings = webkit_web_view_get_settings(view);
    webkit_settings_set_enable_webgl(settings, FALSE);
    webkit_settings_set_hardware_acceleration_policy(settings, WEBKIT_HARDWARE_ACCELERATION_POLICY_NEVER); /* graphics drivers are the usual reason WebKit fails */

    GtkWidget *window = gtk_window_new(GTK_WINDOW_TOPLEVEL), *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 0);
    gtk_window_set_title(GTK_WINDOW(window), argv[1]);
    GdkRectangle screen = { 0, 0, 0, 860 };
    GdkMonitor *monitor = gdk_display_get_monitor(gdk_display_get_default(), 0);
    if (monitor)
        gdk_monitor_get_workarea(monitor, &screen);
    gtk_window_set_default_size(GTK_WINDOW(window), 560, CLAMP(screen.height - 60, 400, 800)); /* the Steam Deck's screen is 800 high */
    gtk_window_set_position(GTK_WINDOW(window), GTK_WIN_POS_CENTER);
    address = gtk_label_new("");
    progress = gtk_progress_bar_new();
    notice = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 0);
    gtk_style_context_add_class(gtk_widget_get_style_context(notice), "notice");
    notice_text = gtk_label_new("");
    gtk_label_set_line_wrap(GTK_LABEL(notice_text), TRUE);
    gtk_box_pack_start(GTK_BOX(notice), notice_text, TRUE, TRUE, 10);
    gtk_widget_set_margin_top(notice_text, 10);
    gtk_widget_set_margin_bottom(notice_text, 10);
    GtkWidget *other = gtk_button_new_with_label("Trouble signing in? Use your web browser instead");
    gtk_style_context_add_class(gtk_widget_get_style_context(other), "link");
    gtk_container_add(GTK_CONTAINER(window), box);
    gtk_box_pack_start(GTK_BOX(box), address, FALSE, FALSE, 8);
    gtk_box_pack_start(GTK_BOX(box), progress, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), notice, FALSE, FALSE, 0);
    gtk_box_pack_start(GTK_BOX(box), GTK_WIDGET(view), TRUE, TRUE, 0);
    gtk_box_pack_start(GTK_BOX(box), other, FALSE, FALSE, 0);
    gtk_widget_set_no_show_all(notice, TRUE);
    gtk_widget_show(notice_text);

    prepare(view, window);
    g_signal_connect(view, "resource-load-started", G_CALLBACK(on_resource), NULL);
    g_signal_connect(view, "load-changed", G_CALLBACK(on_load), NULL);
    g_signal_connect(view, "notify::uri", G_CALLBACK(on_uri), address);
    g_signal_connect(view, "notify::estimated-load-progress", G_CALLBACK(on_progress), NULL);
    g_signal_connect(view, "web-process-terminated", G_CALLBACK(on_crash), NULL);
    g_signal_connect(other, "clicked", G_CALLBACK(use_browser), NULL);
    g_signal_connect(window, "destroy", G_CALLBACK(gtk_main_quit), NULL);

    start(view);
    gtk_widget_show_all(window);
    gtk_widget_grab_focus(GTK_WIDGET(view));
    gtk_window_present(GTK_WINDOW(window));
    gtk_main();
    return result;
}
