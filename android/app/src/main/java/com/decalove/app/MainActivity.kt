package com.decalove.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.decalove.app.navigation.DecaLoveNavHost
import com.decalove.app.presentation.RootViewModel
import com.decalove.app.ui.theme.DecaLoveTheme
import com.decalove.app.ui.theme.Vn
import dagger.hilt.android.AndroidEntryPoint

@AndroidEntryPoint
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        window.isNavigationBarContrastEnforced = false

        setContent {
            val root: RootViewModel = hiltViewModel()
            val preferences by root.preferences.collectAsStateWithLifecycle()
            DecaLoveTheme(highContrast = preferences.highContrast) {
                DecaLoveNavHost(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(Vn.Ink),
                )
            }
        }
    }
}