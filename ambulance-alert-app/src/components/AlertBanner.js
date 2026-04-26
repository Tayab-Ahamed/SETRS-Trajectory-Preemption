import { StyleSheet, Text, View } from "react-native";

const toneByLevel = {
  SOFT: {
    backgroundColor: "#153221",
    borderColor: "#2f8f57",
  },
  WARNING: {
    backgroundColor: "#3b2c14",
    borderColor: "#d69d3d",
  },
  URGENT: {
    backgroundColor: "#431a1a",
    borderColor: "#f05a4f",
  },
  CLEARED: {
    backgroundColor: "#162733",
    borderColor: "#5ba6ff",
  },
};

export default function AlertBanner({ level, etaSec, message }) {
  if (!level) {
    return null;
  }

  const tone = toneByLevel[level] ?? toneByLevel.SOFT;

  return (
    <View style={[styles.banner, tone]}>
      <Text style={styles.title}>
        {level === "CLEARED" ? "Corridor Cleared" : `Ambulance Approaching (${level})`}
      </Text>
      <Text style={styles.copy}>
        {message ?? (level === "CLEARED" ? "Ambulance has passed your corridor." : `Move left and clear lane. ETA ${etaSec ?? "--"}s`)}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    borderWidth: 1,
    borderRadius: 18,
    paddingHorizontal: 16,
    paddingVertical: 14,
    marginBottom: 14,
  },
  title: {
    color: "#f5f7f8",
    fontSize: 16,
    fontWeight: "700",
  },
  copy: {
    color: "#dbe3e7",
    marginTop: 4,
    fontSize: 13,
    lineHeight: 18,
  },
});
