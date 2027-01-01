# Only for the build type "shrunk", on top of proguard-rules.pro: what the tests in the emulator call. R8 looks at the app alone and
# removes or inlines what only the test APK uses. A NoClassDefFoundError or NoSuchMethodError there means a line is missing here.
# Never put here what the app itself needs: that belongs into proguard-rules.pro, or the release breaks.

# The app's classes the tests call (interfaces too: the tests implement them). The plugin, the background job and its bridges stay
# as in the release, apart from the one method of the plugin below.
-keep class io.github.migl06.foliowarden.AppLock { *; }
-keep class io.github.migl06.foliowarden.BrokerData { *; }
-keep class io.github.migl06.foliowarden.BrokerLink { *; }
-keep class io.github.migl06.foliowarden.BrokerLink$* { *; }
-keep class io.github.migl06.foliowarden.BrokerProxy { *; }
-keep class io.github.migl06.foliowarden.BrokerProxy$Dialer { *; }
-keep class io.github.migl06.foliowarden.BrokerTestNet { *; }
-keep class io.github.migl06.foliowarden.BrokerTestVpn { *; }
-keep class io.github.migl06.foliowarden.DataKey { *; }
-keep class io.github.migl06.foliowarden.DepotWidget { *; }
-keep class io.github.migl06.foliowarden.HiddenWeb { *; }
-keep class io.github.migl06.foliowarden.HiddenWeb$Callback { *; }
-keep class io.github.migl06.foliowarden.IrohSync { *; }
-keep class io.github.migl06.foliowarden.MainActivity { *; }
-keep class io.github.migl06.foliowarden.SealedBox { *; }
-keep class io.github.migl06.foliowarden.Texts { *; }
-keep class io.github.migl06.foliowarden.WidgetChoice { *; }
-keep class io.github.migl06.foliowarden.WidgetData { *; }
-keep class io.github.migl06.foliowarden.WidgetDepot { *; }
-keep class io.github.migl06.foliowarden.WidgetDepot$Position { *; }
-keep class io.github.migl06.foliowarden.WidgetDraw { *; }
-keep class io.github.migl06.foliowarden.WidgetDraw$Kind { *; }
-keepclassmembers class io.github.migl06.foliowarden.DepotNativePlugin { static *** keyAnswer(android.content.Context); }
-keep class io.github.migl06.foliowarden.R$id { int w_*; }
-keep class io.github.migl06.foliowarden.R$string { int native_open_app; }

# Libraries that the test APK takes from the app instead of bringing its own copy.
-keep class com.getcapacitor.Bridge { *; }
-keep class com.getcapacitor.JSObject { *; }
-keep class com.google.common.util.concurrent.ListenableFuture { *; }
-keep class androidx.concurrent.futures.** { *; }
-keep class androidx.tracing.** { *; }
-keep class androidx.core.view.ViewCompat { *; }
-keep class androidx.core.view.WindowCompat { *; }
-keep class androidx.core.view.WindowInsetsCompat { *; }
-keep class androidx.core.view.WindowInsetsCompat$Type { *; }
-keep class androidx.core.view.WindowInsetsControllerCompat { *; }
-keep class androidx.webkit.Profile { *; }
-keep class androidx.webkit.ProfileStore { *; }
-keep class androidx.webkit.WebViewFeature { *; }
-keep class kotlin.** { *; }
-keep class kotlinx.coroutines.BuildersKt { *; }
-keep class kotlinx.coroutines.CancellableContinuation { *; }
-keep class kotlinx.coroutines.CancellableContinuationImpl { *; }
-keep class kotlinx.coroutines.Dispatchers { *; }
-keep class kotlinx.coroutines.ExecutorsKt { *; }
-keep class kotlinx.coroutines.MainCoroutineDispatcher { *; }
-keep class kotlinx.coroutines.TimeoutKt { *; }
