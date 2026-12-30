import Foundation

extension AppStateManager {
    struct LivingContextParseResult {
        var eqSummary: String = ""
        var eqReadiness: String = ""
        var eqPath: String = ""
        var eqTier: String = ""
        var eqAge: Double = 0.0
        var eqMtime: Int? = nil
        var eqAgeDays: Int? = nil
        var eqBasis: String = ""
        var eqWakeTime: String? = nil
        var eqSleepStart: String? = nil
        var eqContributors: [String] = []
        var oReadiness: Int? = nil
        var oSleep: Int? = nil
        var oSleepHours: Double? = nil
        var oTemp: Double? = nil
        var rIsSynthetic: Bool = false
        var rSourceMode: String = ""

        var wSummary: String = ""
        var wDetails: [String: Any]? = nil

        var wAlignTitle: String = "Rest / Active Recovery"
        var wAlignSub: String = "Autonomous circadian pacing"
        var wAlignIcon: String = "bed.double.fill"
        var wAlignTint: String = "teal"
        var wAlignLastTrained: Int? = nil
        var wAlignDaysSince: Int? = nil
    }

    func parseLivingContext(from json: [String: Any]) -> LivingContextParseResult {
        var res = LivingContextParseResult(
            wAlignTitle: self.workoutAlignmentTitle,
            wAlignSub: self.workoutAlignmentSubtitle,
            wAlignIcon: self.workoutAlignmentIcon,
            wAlignTint: self.workoutAlignmentTint
        )

        if let eqData = json["equilibrium_readiness"] as? [String: Any] {
            res.eqSummary = eqData.stringValue(forKey: "summary")
            res.eqReadiness = eqData.stringValue(forKey: "readiness", default: "normal")
            res.eqPath = eqData.stringValue(forKey: "source_file")
            res.eqTier = eqData.stringValue(forKey: "source_tier")
            res.eqAge = eqData.doubleValue(forKey: "source_age_hours")
            res.eqMtime = eqData["source_mtime_epoch"] as? Int
            res.eqAgeDays = eqData["source_age_days"] as? Int
            res.eqBasis = eqData.stringValue(forKey: "basis")
            res.eqWakeTime = eqData["wake_time"] as? String
            res.eqSleepStart = eqData["sleep_start"] as? String
            res.rIsSynthetic = eqData.boolValue(forKey: "readiness_is_synthetic")
            res.rSourceMode = eqData.stringValue(forKey: "source")
            if let contribs = eqData["contributors"] as? [String] {
                res.eqContributors = contribs
            }
            let topReadiness = (eqData["readiness_score"] as? NSNumber)?.intValue
            let topSleep = (eqData["sleep_score"] as? NSNumber)?.intValue
            let topSleepHours = (eqData["sleep_hours"] as? NSNumber)?.doubleValue
            let topTemp = (eqData["temp_deviation_c"] as? NSNumber)?.doubleValue
            let ouraDict = eqData["oura"] as? [String: Any]
            let oReadiness = (ouraDict?["readiness_score"] as? NSNumber)?.intValue
            let oSleep = (ouraDict?["sleep_score"] as? NSNumber)?.intValue
            let oSleepHours = (ouraDict?["total_sleep_hours"] as? NSNumber)?.doubleValue
            let oTemp = (ouraDict?["temp_deviation_c"] as? NSNumber)?.doubleValue
            if res.rSourceMode == "equilibrium_bridge" {
                res.oReadiness = topReadiness ?? oReadiness
                res.oSleep = topSleep ?? oSleep
                res.oSleepHours = topSleepHours ?? oSleepHours
                res.oTemp = topTemp ?? oTemp
            } else {
                res.oReadiness = oReadiness ?? topReadiness
                res.oSleep = oSleep ?? topSleep
                res.oSleepHours = oSleepHours ?? topSleepHours
                res.oTemp = oTemp ?? topTemp
            }
        }

        if let w = json["weather"] as? [String: Any], w["available"] as? Bool == true {
            res.wDetails = w
            let tempF = w["temp_f"] as? Int ?? 65
            let cond = w["condition"] as? String ?? "Clear"
            let city = w["city"] as? String ?? ""
            let season = w["season"] as? String ?? ""
            if !city.isEmpty {
                res.wSummary = "\(tempF)°F \(cond) • \(season) in \(city)"
            } else {
                res.wSummary = "\(tempF)°F \(cond) • \(season)"
            }
        }

        if let wa = json["workout_alignment"] as? [String: Any] {
            res.wAlignTitle = wa.stringValue(forKey: "title", default: res.wAlignTitle)
            res.wAlignSub = wa.stringValue(forKey: "subtitle", default: res.wAlignSub)
            res.wAlignIcon = wa.stringValue(forKey: "icon", default: res.wAlignIcon)
            res.wAlignTint = wa.stringValue(forKey: "tint", default: res.wAlignTint)
            res.wAlignLastTrained = wa["last_trained_at"] as? Int
            res.wAlignDaysSince = wa["days_since_trained"] as? Int
        }

        return res
    }

    func applyLivingContext(_ res: LivingContextParseResult) {
        var changed = false
        changed = assignIfChanged(&self.telemetryService.equilibriumSummary, res.eqSummary) || changed
        changed = assignIfChanged(&self.telemetryService.equilibriumReadiness, res.eqReadiness) || changed
        changed = assignIfChanged(&self.telemetryService.equilibriumSourcePath, res.eqPath) || changed
        changed = assignIfChanged(&self.telemetryService.equilibriumSourceTier, res.eqTier) || changed
        changed = assignIfChanged(&self.telemetryService.equilibriumSourceAgeHours, res.eqAge) || changed
        changed = assignIfChanged(&self.telemetryService.equilibriumSourceMtimeEpoch, res.eqMtime) || changed
        changed = assignIfChanged(&self.telemetryService.equilibriumSourceAgeDays, res.eqAgeDays) || changed
        changed = assignIfChanged(&self.telemetryService.readinessBasis, res.eqBasis) || changed
        changed = assignIfChanged(&self.telemetryService.readinessWakeTime, res.eqWakeTime) || changed
        changed = assignIfChanged(&self.telemetryService.readinessSleepStart, res.eqSleepStart) || changed
        changed = assignIfChanged(&self.telemetryService.equilibriumContributors, res.eqContributors) || changed
        changed = assignIfChanged(&self.telemetryService.ouraReadinessScore, res.oReadiness) || changed
        changed = assignIfChanged(&self.telemetryService.ouraSleepScore, res.oSleep) || changed
        changed = assignIfChanged(&self.telemetryService.ouraTotalSleepHours, res.oSleepHours) || changed
        changed = assignIfChanged(&self.telemetryService.ouraTempDeviationC, res.oTemp) || changed
        changed = assignIfChanged(&self.telemetryService.readinessIsSynthetic, res.rIsSynthetic) || changed
        changed = assignIfChanged(&self.telemetryService.readinessSourceMode, res.rSourceMode) || changed
        changed = assignIfChanged(&self.telemetryService.weatherSummary, res.wSummary) || changed
        let weatherEqual: Bool
        switch (self.telemetryService.weatherDetails, res.wDetails) {
        case (nil, nil): weatherEqual = true
        case let (lhs?, rhs?): weatherEqual = NSDictionary(dictionary: lhs).isEqual(to: rhs)
        default: weatherEqual = false
        }
        if !weatherEqual {
            self.telemetryService.weatherDetails = res.wDetails
            changed = true
        }
        changed = assignIfChanged(&self.telemetryService.workoutAlignmentTitle, res.wAlignTitle) || changed
        changed = assignIfChanged(&self.telemetryService.workoutAlignmentSubtitle, res.wAlignSub) || changed
        changed = assignIfChanged(&self.telemetryService.workoutAlignmentIcon, res.wAlignIcon) || changed
        changed = assignIfChanged(&self.telemetryService.workoutAlignmentTint, res.wAlignTint) || changed
        changed = assignIfChanged(&self.telemetryService.workoutLastTrainedAt, res.wAlignLastTrained) || changed
        changed = assignIfChanged(&self.telemetryService.workoutDaysSinceTrained, res.wAlignDaysSince) || changed
        if changed || self.telemetryService.lastContextRefreshEpoch == nil {
            self.telemetryService.lastContextRefreshEpoch = Int(Date().timeIntervalSince1970)
        }
    }
}
