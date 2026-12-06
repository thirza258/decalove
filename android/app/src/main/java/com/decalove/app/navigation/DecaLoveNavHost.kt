package com.decalove.app.navigation

import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.foundation.layout.fillMaxSize
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.decalove.app.presentation.about.AboutScreen
import com.decalove.app.presentation.characters.CharactersScreen
import com.decalove.app.presentation.game.GameScreen
import com.decalove.app.presentation.home.HomeScreen
import com.decalove.app.presentation.library.LibraryScreen
import com.decalove.app.presentation.newgame.NewGameScreen
import com.decalove.app.presentation.settings.SettingsScreen

private object Routes {
    const val HOME = "home"
    const val LIBRARY = "library"
    const val NEW_GAME = "new-game"
    const val CHARACTERS = "characters"
    const val SETTINGS = "settings"
    const val ABOUT = "about"
    const val GAME = "game/{gameId}?isNew={isNew}"

    fun game(gameId: String, isNew: Boolean): String =
        "game/${Uri.encode(gameId)}?isNew=$isNew"
}

@Composable
fun DecaLoveNavHost(modifier: Modifier = Modifier) {
    val navController = rememberNavController()

    fun backHome() {
        if (!navController.popBackStack()) {
            navController.navigate(Routes.HOME) { launchSingleTop = true }
        }
    }

    fun leaveGame() {
        navController.navigate(Routes.LIBRARY) {
            popUpTo(Routes.HOME) { inclusive = false }
            launchSingleTop = true
        }
    }

    NavHost(
        navController = navController,
        startDestination = Routes.HOME,
        modifier = modifier.fillMaxSize(),
    ) {
        composable(Routes.HOME) {
            HomeScreen(
                onContinue = { gameId -> navController.navigate(Routes.game(gameId, false)) },
                onNewGame = { navController.navigate(Routes.NEW_GAME) },
                onLibrary = { navController.navigate(Routes.LIBRARY) },
                onCharacters = { navController.navigate(Routes.CHARACTERS) },
                onSettings = { navController.navigate(Routes.SETTINGS) },
                onAbout = { navController.navigate(Routes.ABOUT) },
            )
        }
        composable(Routes.LIBRARY) {
            LibraryScreen(
                onBack = { backHome() },
                onPlay = { gameId -> navController.navigate(Routes.game(gameId, false)) },
                onNewGame = { navController.navigate(Routes.NEW_GAME) },
            )
        }
        composable(Routes.NEW_GAME) {
            NewGameScreen(
                onBack = { backHome() },
                onCreated = { gameId ->
                    navController.navigate(Routes.game(gameId, true)) {
                        popUpTo(Routes.NEW_GAME) { inclusive = true }
                        launchSingleTop = true
                    }
                },
            )
        }
        composable(
            route = Routes.GAME,
            arguments = listOf(
                navArgument("gameId") { type = NavType.StringType },
                navArgument("isNew") {
                    type = NavType.BoolType
                    defaultValue = false
                },
            ),
        ) {
            GameScreen(onLeave = { leaveGame() })
        }
        composable(Routes.CHARACTERS) {
            CharactersScreen(onBack = { backHome() })
        }
        composable(Routes.SETTINGS) {
            SettingsScreen(
                onBack = { backHome() },
                onAbout = { navController.navigate(Routes.ABOUT) },
            )
        }
        composable(Routes.ABOUT) {
            AboutScreen(onBack = { backHome() })
        }
    }
}