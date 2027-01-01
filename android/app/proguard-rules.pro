# R8 rules of the release build (and of "shrunk", the same for the tests in the emulator).
# Capacitor, AndroidX and the coroutines bring rules of their own; Android keeps @JavascriptInterface and what the manifest names.

# The code is open: names stay, so that a crash report can be read without a mapping file.
-dontobfuscate
-keepattributes SourceFile,LineNumberTable

# JNA and iroh's bindings find classes, methods and fields by name, from Java and from native code.
-keep class com.sun.jna.** { *; }
-keep class * extends com.sun.jna.Structure { *; }
-keep class * implements com.sun.jna.Callback { *; }
-keep class * implements com.sun.jna.Library { *; }
-keep class computer.iroh.** { *; }
# JNA's helpers for windows on a desktop computer
-dontwarn java.awt.**
