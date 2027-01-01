# The page calls these by name, as window.NowcastApp
-keepclassmembers class io.github.fan07.nowcast.MainActivity$Bridge {
    @android.webkit.JavascriptInterface <methods>;
}
