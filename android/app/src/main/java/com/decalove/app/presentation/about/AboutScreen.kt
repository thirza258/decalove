package com.decalove.app.presentation.about

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.decalove.app.BuildConfig
import com.decalove.app.ui.components.BackRow
import com.decalove.app.ui.components.DividerLine
import com.decalove.app.ui.components.Eyebrow
import com.decalove.app.ui.components.VnBackdrop
import com.decalove.app.ui.components.VnGlassPanel
import com.decalove.app.ui.theme.Vn

@Composable
fun AboutScreen(onBack: () -> Unit) {
    VnBackdrop {
        Column(
            Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .statusBarsPadding()
                .navigationBarsPadding()
                .padding(horizontal = 20.dp, vertical = 12.dp),
        ) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                BackRow(onBack = onBack)
            }
            Spacer(Modifier.height(22.dp))
            Eyebrow("About")
            Text(
                "DecaLove",
                style = MaterialTheme.typography.displayMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Text(
                "Version ${BuildConfig.VERSION_NAME} · ${BuildConfig.BUILD_TYPE}",
                style = MaterialTheme.typography.labelMedium,
                color = Vn.Mist,
            )
            Spacer(Modifier.height(18.dp))
            Text(
                "A visual novel where the story is written for you, not just played by you. " +
                    "The Android app is a native window onto the same DecaLove engine used by the web and " +
                    "Ren'Py clients: the Director, narrative agent, validator, memory and relationship " +
                    "ledger all live on the backend.",
                modifier = Modifier.widthIn(max = 700.dp),
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurface,
            )

            Spacer(Modifier.height(22.dp))
            DividerLine()
            Spacer(Modifier.height(18.dp))

            Section("A note on the story") {
                Text(
                    "Every line and every relationship change is generated at runtime and validated by the " +
                        "server. Characters remember what was delivered, not what was merely proposed. " +
                        "Endings are earned from how the year was played, and the same save stays consistent " +
                        "across clients.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    "This is fiction. The characters are fictional, the school is fictional, and the story " +
                        "does not depict real people or real events.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            Spacer(Modifier.height(18.dp))
            Section("Privacy") {
                Text(
                    "No provider API keys or production credentials are in this app. The app talks only to " +
                        "the DecaLove story service you configured. Your player name, pronouns and typed " +
                        "actions are sent to that service to write the story; they are not sent to any " +
                        "analytics provider and are not written to Android logs.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    "The backend currently issues anonymous game IDs and does not provide accounts. Stories " +
                        "are therefore not protected by a mobile account login; anyone with access to this " +
                        "device or to the server may be able to open them. On a shared deployment the " +
                        "server's story list is not account-scoped either, so do not treat it as private. " +
                        "This app does not invent a separate account system.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    "Saved pages, reading positions, preferences and artwork cache stay on this device. " +
                        "Clearing them in Settings does not delete the story from the server.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            Spacer(Modifier.height(18.dp))
            Section("Audio and voice") {
                Text(
                    "The current backend exposes no text-to-speech or music endpoint, so this release has no " +
                        "voice playback. The app deliberately does not synthesize character voices itself: " +
                        "the story service remains the only source of truth for what a character says.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            Spacer(Modifier.height(18.dp))
            Section("Credits") {
                Text(
                    "Story engine and DecaLove world: the DecaLove project. Native client: Kotlin, " +
                        "Jetpack Compose, Hilt, Retrofit, Room, DataStore and Coil. The visual novel " +
                        "interface is original to this client and follows the same authored opening as the " +
                        "web and Ren'Py builds.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            Spacer(Modifier.height(18.dp))
            Section("Terms") {
                Text(
                    "This software is provided as-is for personal, interactive fiction. Generated prose can " +
                        "be surprising or wrong; it is not advice. Do not use the app to harass real people or " +
                        "to attempt to reproduce a real person's likeness. The server's content boundaries are " +
                        "part of the story contract and cannot be overridden by this client.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            Spacer(Modifier.height(28.dp))
        }
    }
}

@Composable
private fun Section(title: String, body: @Composable () -> Unit) {
    VnGlassPanel(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(18.dp)) {
            Text(
                title,
                style = MaterialTheme.typography.titleLarge,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Spacer(Modifier.height(7.dp))
            body()
        }
    }
}