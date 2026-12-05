package com.decalove.app.core.network

import com.decalove.app.domain.model.AssetRef
import com.decalove.app.domain.model.AssetStatus
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Turns the two shapes the API serves into absolute URLs Coil can load:
 * object-store URLs (already absolute) and API-relative proxy paths. Static authored
 * art lives under the API's `/static/images/` route, so it resolves through the same
 * configured base.
 */
@Singleton
class AssetUrlResolver @Inject constructor(
    private val config: ServerConfigStore,
) {
    fun resolve(ref: AssetRef?): String? {
        if (ref?.status != AssetStatus.READY) return null
        val base = config.currentBaseUrl

        // Prefer the API's own proxy. The object store may hand out a presigned URL on
        // another host; fetching it directly would let a compromised or misconfigured
        // backend turn every image into a request to an arbitrary third-party origin.
        val assetId = ref.assetId
        if (!assetId.isNullOrBlank()) {
            if (!assetId.matches(ASSET_ID)) return null
            return ServerUrl.resolve(base, "assets/$assetId/view")
        }

        val resolved = ServerUrl.resolve(base, ref.url) ?: return null
        val baseOrigin = ServerUrl.origin(base) ?: return null
        val targetOrigin = ServerUrl.origin(resolved) ?: return null
        return resolved.takeIf { targetOrigin == baseOrigin }
    }

    fun staticBackground(locationId: String?, timeOfDay: String? = null): String? =
        staticBackgroundCandidates(locationId, timeOfDay).firstOrNull()

    fun staticBackgroundCandidates(locationId: String?, timeOfDay: String? = null): List<String> {
        if (locationId.isNullOrBlank()) return emptyList()
        val base = ServerUrl.resolve(config.currentBaseUrl, "static/images/bg/") ?: return emptyList()
        return listOfNotNull(
            timeOfDay?.takeIf { it.isNotBlank() }?.let { "${locationId}_${it}.png" },
            "$locationId.png",
        ).distinct().map { base + it }
    }

    fun staticSprite(characterId: String?, expression: String?): String? =
        staticSpriteCandidates(characterId, expression).firstOrNull()

    fun staticSpriteCandidates(characterId: String?, expression: String?): List<String> {
        if (characterId.isNullOrBlank()) return emptyList()
        val base = ServerUrl.resolve(
            config.currentBaseUrl,
            "static/images/characters/",
        ) ?: return emptyList()
        return buildList {
            if (!expression.isNullOrBlank()) add("$base$characterId/${expression}.png")
            add("$base$characterId.png")
        }.distinct()
    }

    private companion object {
        val ASSET_ID = Regex("^[A-Za-z0-9_-]{1,128}$")
    }
}