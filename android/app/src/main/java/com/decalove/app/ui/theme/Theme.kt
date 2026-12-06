package com.decalove.app.ui.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

object Vn {
    val Ink = Color(0xFF080B12)
    val Night = Color(0xFF0E1420)
    val Panel = Color(0xFF141C2A)
    val PanelRaised = Color(0xFF1B2536)
    val Rose = Color(0xFFE86A8A)
    val RoseSoft = Color(0xFFF3A2B6)
    val Gold = Color(0xFFF0C987)
    val Jade = Color(0xFF78C6B0)
    val Mist = Color(0xFFA9B4C8)
    val Paper = Color(0xFFF7F2E8)
    val Danger = Color(0xFFFF8E84)
    val Outline = Color(0xFF354159)
    val Scrim = Color(0xCC050810)
}

private val BaseScheme = darkColorScheme(
    primary = Vn.Rose,
    onPrimary = Color(0xFF2A0912),
    primaryContainer = Color(0xFF4B2030),
    onPrimaryContainer = Vn.RoseSoft,
    secondary = Vn.Gold,
    onSecondary = Color(0xFF2A2008),
    secondaryContainer = Color(0xFF3B2F16),
    onSecondaryContainer = Color(0xFFFFE4AC),
    tertiary = Vn.Jade,
    onTertiary = Color(0xFF06201A),
    background = Vn.Ink,
    onBackground = Vn.Paper,
    surface = Vn.Panel,
    onSurface = Vn.Paper,
    surfaceVariant = Vn.PanelRaised,
    onSurfaceVariant = Vn.Mist,
    outline = Vn.Outline,
    outlineVariant = Color(0xFF253044),
    error = Vn.Danger,
    onError = Color(0xFF2B0705),
)

private val HighContrastScheme = darkColorScheme(
    primary = Color(0xFFFFD166),
    onPrimary = Color.Black,
    primaryContainer = Color(0xFF3A2C00),
    onPrimaryContainer = Color.White,
    secondary = Color(0xFFFFB3C6),
    onSecondary = Color.Black,
    secondaryContainer = Color(0xFF3A1822),
    onSecondaryContainer = Color.White,
    tertiary = Color(0xFF9BF3D9),
    onTertiary = Color.Black,
    background = Color.Black,
    onBackground = Color.White,
    surface = Color(0xFF0B0B0B),
    onSurface = Color.White,
    surfaceVariant = Color(0xFF181818),
    onSurfaceVariant = Color(0xFFE6E6E6),
    outline = Color.White,
    outlineVariant = Color(0xFF9A9A9A),
    error = Color(0xFFFF9A9A),
    onError = Color.Black,
)

private val Display = FontFamily.Serif
private val Body = FontFamily.SansSerif

private val VnTypography = Typography(
    displayLarge = TextStyle(
        fontFamily = Display,
        fontWeight = FontWeight.Medium,
        fontSize = 54.sp,
        lineHeight = 60.sp,
        letterSpacing = 1.2.sp,
    ),
    displayMedium = TextStyle(
        fontFamily = Display,
        fontWeight = FontWeight.Medium,
        fontSize = 40.sp,
        lineHeight = 46.sp,
        letterSpacing = 0.8.sp,
    ),
    headlineLarge = TextStyle(
        fontFamily = Display,
        fontWeight = FontWeight.Medium,
        fontSize = 32.sp,
        lineHeight = 38.sp,
    ),
    headlineMedium = TextStyle(
        fontFamily = Display,
        fontWeight = FontWeight.Medium,
        fontSize = 26.sp,
        lineHeight = 32.sp,
    ),
    titleLarge = TextStyle(
        fontFamily = Display,
        fontWeight = FontWeight.Medium,
        fontSize = 22.sp,
        lineHeight = 28.sp,
    ),
    titleMedium = TextStyle(
        fontFamily = Body,
        fontWeight = FontWeight.SemiBold,
        fontSize = 17.sp,
        lineHeight = 22.sp,
        letterSpacing = 0.2.sp,
    ),
    bodyLarge = TextStyle(
        fontFamily = Body,
        fontWeight = FontWeight.Normal,
        fontSize = 18.sp,
        lineHeight = 28.sp,
        letterSpacing = 0.15.sp,
    ),
    bodyMedium = TextStyle(
        fontFamily = Body,
        fontWeight = FontWeight.Normal,
        fontSize = 15.sp,
        lineHeight = 22.sp,
    ),
    labelLarge = TextStyle(
        fontFamily = Body,
        fontWeight = FontWeight.SemiBold,
        fontSize = 14.sp,
        lineHeight = 18.sp,
        letterSpacing = 0.8.sp,
    ),
    labelMedium = TextStyle(
        fontFamily = Body,
        fontWeight = FontWeight.Medium,
        fontSize = 11.sp,
        lineHeight = 14.sp,
        letterSpacing = 1.4.sp,
    ),
)

private val VnShapes = Shapes(
    extraSmall = RoundedCornerShape(6.dp),
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(16.dp),
    large = RoundedCornerShape(24.dp),
    extraLarge = RoundedCornerShape(32.dp),
)

@Composable
fun DecaLoveTheme(
    highContrast: Boolean = false,
    content: @Composable () -> Unit,
) {
    MaterialTheme(
        colorScheme = if (highContrast) HighContrastScheme else BaseScheme,
        typography = VnTypography,
        shapes = VnShapes,
        content = content,
    )
}