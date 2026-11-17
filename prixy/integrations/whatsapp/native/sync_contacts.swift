import Foundation
import Contacts

struct ContactEntry: Codable {
    let name: String
    let phone_number: String
    let label: String
}

let store = CNContactStore()
let status = CNContactStore.authorizationStatus(for: .contacts)

func fetchAndPrintContacts() {
    let keys = [
        CNContactGivenNameKey as CNKeyDescriptor,
        CNContactFamilyNameKey as CNKeyDescriptor,
        CNContactOrganizationNameKey as CNKeyDescriptor,
        CNContactPhoneNumbersKey as CNKeyDescriptor
    ]
    let request = CNContactFetchRequest(keysToFetch: keys)
    var entries: [ContactEntry] = []
    var seen = Set<String>()

    do {
        try store.enumerateContacts(with: request) { contact, _ in
            let fullName = "\(contact.givenName) \(contact.familyName)".trimmingCharacters(in: .whitespacesAndNewlines)
            let name = fullName.isEmpty ? contact.organizationName.trimmingCharacters(in: .whitespacesAndNewlines) : fullName
            if name.isEmpty { return }

            for phoneVal in contact.phoneNumbers {
                let rawNumber = phoneVal.value.stringValue
                let cleanedDigits = rawNumber.replacingOccurrences(of: "[^0-9+]", with: "", options: .regularExpression)
                if cleanedDigits.count >= 7 {
                    let dedupeKey = "\(name.lowercased())|\(cleanedDigits)"
                    if !seen.contains(dedupeKey) {
                        seen.insert(dedupeKey)
                        let labelName = CNLabeledValue<CNPhoneNumber>.localizedString(forLabel: phoneVal.label ?? "Mobile")
                        entries.append(ContactEntry(name: name, phone_number: cleanedDigits, label: labelName))
                    }
                }
            }
        }
        let encoder = JSONEncoder()
        encoder.outputFormatting = .prettyPrinted
        let data = try encoder.encode(entries)
        if let jsonStr = String(data: data, encoding: .utf8) {
            print(jsonStr)
        }
    } catch {
        fputs("ERROR: Failed to enumerate contacts: \(error.localizedDescription)\n", stderr)
        exit(1)
    }
}

switch status {
case .authorized:
    fetchAndPrintContacts()
case .notDetermined:
    let sema = DispatchSemaphore(value: 0)
    var accessGranted = false
    store.requestAccess(for: .contacts) { granted, _ in
        accessGranted = granted
        sema.signal()
    }
    _ = sema.wait(timeout: .now() + 30.0)
    if accessGranted {
        fetchAndPrintContacts()
    } else {
        fputs("DENIED: Permission to access Contacts was not granted.\n", stderr)
        exit(2)
    }
case .denied, .restricted:
    fputs("DENIED: Permission to access Contacts was denied or restricted.\n", stderr)
    exit(2)
@unknown default:
    fputs("ERROR: Unknown authorization status.\n", stderr)
    exit(1)
}
