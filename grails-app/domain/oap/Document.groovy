package oap

class Document {

    public static final String NOT_FOUND = "Not Found"
    public static enum DOC_SOURCES {
        OME_XML,
        OME_XML_ME,
        OCADS_XML,
        OCADS_XML_ME,
        OADS_XML,
        OADS_XML_ME,
        SPREADSHEET
    }

    String docType
    String datasetIdentifier
    String lastModified
    transient Long dbId
    transient Long dbVersion
    String source

    List<Platform> platforms
    List<Investigator> investigators
    List<Variable> variables
    List<Co2> co2vars
    List<Funding> funding

    static hasOne = [dataSubmitter: DataSubmitter,
                     citation: Citation,
                     timeAndLocation: TimeAndLocation,
                     dic: Dic,
                     pco2a: Pco2a,
                     ta: Ta,
                     ph: Ph,
                     pco2d: Pco2d,
                     sst: SST,
                     ssp: SSP,
                     sal: Salinity,
                     docType: String,
                     source: String]
    static hasMany = [platforms:Platform,
                      investigators: Investigator,
                      variables: Variable,
                      co2vars: Co2,
                      funding: Funding]
    static mapping = {
        platforms (cascade: 'all-delete-orphan')
        investigators (cascade: 'all-delete-orphan')
        variables (cascade: 'all-delete-orphan',lazy: false)
        co2vars (cascade: 'all-delete-orphan',lazy: false)
        dataSubmitter (cascade: 'all-delete-orphan')
        citation (cascade: 'all-delete-orphan')
        timeAndLocation (cascade: 'all-delete-orphan')
        dic (cascade: 'all-delete-orphan')
        ta (cascade: 'all-delete-orphan')
        ph (cascade: 'all-delete-orphan')
        pco2a (cascade: 'all-delete-orphan')
        pco2d (cascade: 'all-delete-orphan')
        sst (cascade: 'all-delete-orphan')
        ssp (cascade: 'all-delete-orphan')
        sal (cascade: 'all-delete-orphan')
        funding (cascade: 'all-delete-orphan')
    }
    static constraints = {
        platforms (nullable: true)
        investigators (nullable: true)
        variables (nullable: true)
        co2vars (nullable: true)
        dataSubmitter (nullable: true)
        citation (nullable: true)
        timeAndLocation (nullable: true)
        dic (nullable: true)
        ta (nullable: true)
        ph (nullable: true)
        pco2a (nullable: true)
        pco2d (nullable: true)
        sst (nullable: true)
        ssp (nullable: true)
        sal (nullable: true)
        funding (nullable: true)
        source (nullable: true, default: "N/A")
    }

    def addVariable(Variable v) {
        addToVariables(v)
    }
    def addVariable(Dic v) {
        dic = v
    }
    def addVariable(Ta v) {
        ta = v
    }
    def addVariable(Ph v) {
        ph = v
    }
    def addVariable(Pco2a v) {
        pco2a = v
    }
    def addVariable(Pco2d v) {
        pco2d = v
    }
    def addVariable(SST v) {
        sst = v
    }
    def addVariable(SSP v) {
        ssp = v
    }
    def addVariable(Salinity v) {
        sal = v
    }

    public boolean isEmpty() {
        return (( dataSubmitter == null ) &&
                ( citation == null || citation.isEmpty()) &&
                ( timeAndLocation == null || timeAndLocation.isEmpty() ) &&
                ( dic == null ) &&
                ( pco2a == null ) &&
                ( ta == null ) &&
                ( ph == null ) &&
                ( pco2d == null ) &&
                ( sst == null ) &&
                ( ssp == null ) &&
                ( sal == null ) &&

                ( platforms == null || platforms.isEmpty() ) &&
                ( investigators == null || investigators.isEmpty()) &&
                ( variables == null || variables.isEmpty()) &&
                ( co2vars == null || co2vars.isEmpty()) &&
                ( funding == null || funding.isEmpty()))
    }

    public static boolean emptyOrNull(String s) {
        return ( s == null ||
                 s.trim().isEmpty());
    }
}
