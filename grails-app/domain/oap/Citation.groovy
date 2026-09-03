package oap

class Citation {
    static belongsTo = [document: Document]
    String title
    String datasetAbstract
    Boolean noaaData
    String licenseUrl
    String licenseText
    String useLimitation
    String purpose
    String expocode
    String cruiseId
    String section
    String citationAuthorList
    // The word "references" is a mysql reserved word.
    String scientificReferences
    String supplementalInformation
    String researchProjects
    String keywords

    List<DescribedValue> relatedDatasets

    static constraints = {
        document (nullable: true)
        title (nullable: true, type: 'text')
        datasetAbstract (nullable: true, type: 'text')
        noaaData (nullable: true, type: boolean )
        licenseUrl (nullable: true)
        licenseText (nullable: true, type: 'text')
        useLimitation (nullable: true, type: 'text')
        purpose (nullable: true, type: 'text')
        expocode (nullable: true, type: 'text')
        cruiseId (nullable: true, type: 'text')
        section (nullable: true, type: 'text')
        citationAuthorList (nullable: true, type: 'text')
        scientificReferences (nullable: true, type: 'text')
        supplementalInformation (nullable: true, type: 'text')
        researchProjects(nullable: true, type: 'text')
        keywords(nullable: true, type: 'text')

        relatedDatasets(nullable: true)
    }
    static hasMany = [
        relatedDatasets : DescribedValue
    ]
    static mapping = {
        relatedDatasets(cascade: 'all-delete-orphan')
    }
}
